# ---------------------------------------------------------------------------
# page_filter.tcl -- 依 regex 篩選 OrCAD Capture 設計裡的 schematic page 名稱
#
# 掃描與報表只讀資料庫，不改、不刪、不存檔。會改設計的只有
# ::pgf::prune -commit 1：它在執行中的 Capture 裡，把作用中設計不符合 pattern 的
# 頁刪掉（不存檔）。動手前先備份 .DSN，並關掉所有頁面視窗；對視窗還開著的頁
# 刪頁會讓 Capture 當掉（見下方「刪除」一節與 capture_cookbook topic='pagedelete'）。
#
# keep pattern 是必填參數，沒有預設值，空字串會被拒絕。比中的頁 keep，其他 drop。
# 例如 pattern 為 ^KEEP_ 時（示意）
#     KEEP_POWER  -> keep
#     KEEP_IO     -> keep
#     NOTES       -> drop
#
# 用法（capture_eval，或 Capture 自己的 Tcl console 都一樣）:
#
#     source -encoding utf-8 {<repo>/tools/page_filter.tcl}
#
# <repo> 換成你 clone 這個 repo 的位置（正斜線）。
#
# -encoding utf-8 不能省。Capture 的 [encoding system] 是 cp950，直接 source
# 會把這個檔的中文訊息讀成亂碼（實測 2026-09-01）。
#     ::pgf::main {^KEEP_}                        ;# 掃描並回傳報表文字
#     ::pgf::keep                                 ;# 只要符合的頁名 list
#     ::pgf::drop                                 ;# 只要不符合的頁名 list
#     ::pgf::csv {<work>/pages.csv}               ;# 把上一次掃描結果寫成 CSV
#     ::pgf::pagestats                            ;# 每一頁的 {頁名 零件數 wire數}
#     ::pgf::prune -pattern {^KEEP_}              ;# DRY RUN：列出「不符合」的頁，不刪
#     ::pgf::prune -pattern {^KEEP_} -design {<work>\MY.DSN} -commit 1 -limit 1   ;# 真的刪一頁（試刪）
#     ::pgf::prune -pattern {^KEEP_} -design {<work>\MY.DSN} -commit 1            ;# 真的刪掉全部不符合的頁
#
# 操作的一律是「作用中的設計」。沒有作用中的設計就報錯，不會改挑 session 裡的
# 其他設計。-commit 1 一定要帶 -design <設計的完整路徑>，和作用中的設計相同才刪
# （不分大小寫，\ 與 / 視為相同）。這個路徑會印在 dry run 的報表裡。
#
# 參數在讀設計之前就檢查，不合就報錯，一頁都不刪：選項和值要成對；-commit、-mark
# 只收 0 或 1；-limit、-guard 有給就必須是正整數。不給 -limit 才是不限頁數，給 0 會
# 被拒絕。先不帶 -commit 看過清單再刪。
#
# 注意 Tcl regexp 的錨點是 ^（行首），不是 $（$ 是行尾）。寫成 $KEEP_
# 永遠比不到東西。
#
# 實作上刻意避開的三個坑（見 capture_cookbook topic='basics'）:
#   1. 迴圈沒有 watchdog -- 每個 while 都有硬計數上限 GUARD，寧可停下也不卡死。
#   2. 字串 getter 不回傳字串 -- 一律先配 CString buffer 再 sGetConstCharPtr。
#   3. 每個 New*Iter 要配「iterator 自己的類別」的 destructor：
#      NewViewsIter -> delete_DboLibViewsIter（繼承自 DboLib，不是 DboDesign）
#      NewPagesIter -> delete_DboSchematicPagesIter
#   CString 不個別釋放（原因見下方「名稱」一節），每個程序收尾時呼叫一次行程層級的
#   sReleaseAllCreatedPtrs，掃描與 dry run 也一樣。它會讓這個行程裡先前用 sMake*
#   配置的指標全部失效，所以別的腳本要用的字串，請先解成 Tcl 值再呼叫這裡的程序。
#
# 這支腳本不依賴 capbridge_lib.tcl 的 ::ccbx:: helper，可以獨立 source。
# ---------------------------------------------------------------------------

namespace eval ::pgf {
    variable GUARD   20000

    # Capture 17.2 走完一個 iterator 時寫進 DboState 的代碼（見 ::pgf::advance）
    variable ENDCODE 1022

    variable used    ""
    variable rows    {}
    variable trunc   0
    variable dsn     ""
}

# --- session / design ------------------------------------------------------
# GetActiveDesign 在「schematic page 是 active MDI child」時回 NULL，那是正常
# 狀態不是錯誤，所以接著問專案管理員。兩個都沒有就報錯：session 可以同時開著
# 好幾份設計，挑第一份只是猜。
# pSt 沒有用到，留著是讓既有的呼叫寫法 [::pgf::design $st] 照樣能用。
proc ::pgf::session {} {
    if {![info exists ::DboSession_s_pDboSession]} {
        error "no Capture session global (::DboSession_s_pDboSession missing)"
    }
    set lS $::DboSession_s_pDboSession
    catch {DboSession -this $lS}
    return $lS
}

proc ::pgf::isObj {pObj} { return [expr {$pObj ne "NULL" && $pObj ne ""}] }

proc ::pgf::design {{pSt ""}} {
    set lS [::pgf::session]
    if {![catch {set lD [$lS GetActiveDesign]}] && [::pgf::isObj $lD]} { return $lD }
    if {![catch {set lD [GetActivePMDesign]}] && [::pgf::isObj $lD]} { return $lD }
    error "沒有作用中的設計（GetActiveDesign 與 GetActivePMDesign 都沒有回傳設計）--\
           不會改挑 session 裡的其他設計。請先在專案管理員點一下目標設計再執行。"
}

# 設計路徑的比對：不分大小寫，\ 與 / 視為相同。
proc ::pgf::sameDesign {pA pB} {
    return [string equal [string tolower [string map {\\ /} $pA]] \
                         [string tolower [string map {\\ /} $pB]]]
}

# --- 名稱（CString out-parameter）------------------------------------------
# ☠ 這裡**絕對不能**呼叫 DboTclHelper_sDeleteCString。
#
# live 2026-09-01 逐步探測（每步寫檔標記）：
#     A1 make -> A2 got _<addr>_p_CString -> A3 deleted individually -> [行程死亡]
# A4 從來沒被寫出來，也就是 Capture 死在 sReleaseAllCreatedPtrs 裡面。
#
# 結論：sDeleteCString 釋放了 CString，但**沒有把它從行程層級的「已建立指標」
# 清單移除**，所以之後任何 sReleaseAllCreatedPtrs 都會 double free。而
# capture_inspect 每次收尾都呼叫 sReleaseAllCreatedPtrs —— 於是「我的腳本跑過
# 一次」就等於「下一個 capture_inspect 必死」，中間隔多少個 request 都一樣。
#
# 這也修正了 cookbook basics 第 4 點：「配對 sDelete*，**或**最後呼叫
# sReleaseAllCreatedPtrs」的那個「或」會害人。在這個環境裡只有一條路：
# 全部交給 sReleaseAllCreatedPtrs，個別的 sDelete* 一次都不要碰。
#
# 讀不到或是空的名稱一律報錯，不回傳空字串：空字串比不中 pattern，該保留的頁
# 就會被列進刪除清單。
proc ::pgf::getName {pObj pWhat} {
    set lV ""
    if {[catch {
        set lB [DboTclHelper_sMakeCString]
        $pObj GetName $lB
        set lV [DboTclHelper_sGetConstCharPtr $lB]
    } lErr]} {
        error "讀不到${pWhat}的名稱（GetName: ${lErr}）-- 中止"
    }
    if {[string trim $lV] eq ""} {
        error "${pWhat}的名稱是空的（GetName 沒有寫入名稱）-- 中止"
    }
    # 不釋放：由呼叫端在把字串全部解成 Tcl 值之後統一 ::pgf::release
    return $lV
}

# keep pattern 沒有預設值：沒給或給空字串就拒絕。空的 regex 會比中每一頁，
# 那不會是任何人想要的篩選。
proc ::pgf::needPattern {pPat} {
    if {$pPat eq ""} {
        error "需要 keep pattern（-pattern <regex>，例如 {^KEEP_}），而且不能是空字串"
    }
}

# --- 參數檢查 ---------------------------------------------------------------
# 都在碰設計之前做。不檢查的話，打錯的 -limit 會被當成不限，等於整批全刪。
proc ::pgf::needPairs {pArgs} {
    if {[llength $pArgs] % 2} {
        error "參數要成對（-選項 值），最後一個 '[lindex $pArgs end]' 少了另一半"
    }
}

proc ::pgf::needPosInt {pOpt pVal} {
    if {![string is integer -strict $pVal] || $pVal < 1} {
        error "$pOpt 必須是正整數，收到 '$pVal'"
    }
    return $pVal
}

proc ::pgf::needFlag {pOpt pVal} {
    if {$pVal ne "0" && $pVal ne "1"} { error "$pOpt 只收 0 或 1，收到 '$pVal'" }
    return $pVal
}

# prune 在進 catch 之前先查一次，不合就直接報錯，不會走到 ::pgf::release；
# pruneRun 自己也查，直接呼叫它一樣擋得住。
proc ::pgf::needDesign {pCommit pWant} {
    if {$pCommit && [string trim $pWant] eq ""} {
        error "-commit 1 必須帶 -design <設計的完整路徑> -- 拒絕刪除。\
               先跑一次 dry run，報表的 design 那一行就是這個路徑。"
    }
}

# 一次收掉這個 request 配置的所有 sMake* 指標。
# 順序很重要：呼叫這個之前，所有 CString 都必須已經解成純 Tcl 字串。
proc ::pgf::release {} {
    catch {DboTclHelper_sReleaseAllCreatedPtrs}
}

# --- 走訪 -------------------------------------------------------------------
# iterator 往前一步。回傳物件；正常走完回空字串；其他情況報錯。
#
# 「回 NULL」有兩種意思：走完了，或這一步失敗了。Capture 17.2 連正常走完都會寫
# OK=0、Code=1022（訊息是 At normal end of iteration，實測 2026-08-03），所以只看
# OK 會把每一份正常的設計都當成失敗，要看的是代碼：
#   * OK=1，或 Code 是 1022          -> 正常走完
#   * 讀不到 Code                    -> 改比對訊息裡的 ORDBDLL-1022 或
#                                       At normal end of iteration
#   * 其他代碼                       -> 失敗，報錯
#   * OK 本身讀不到                  -> pStrict 為 1 就報錯（刪頁與驗收），
#                                       為 0 當成走完（只讀的清單）
# 1022 只在 17.2 量過。別的版本若用別的代碼，這裡會報錯，不會拿半份清單去刪。
#
# 每個 iterator 都要配自己的 DboState，不然裡層走完留下的 1022 會蓋掉外層真正的
# 失敗。
proc ::pgf::advance {pIt pMethod pSt pStrict} {
    variable ENDCODE
    set lObj [$pIt $pMethod $pSt]
    if {[::pgf::isObj $lObj]} { return $lObj }

    if {[catch {set lOk [$pSt OK]} lErr]} {
        if {!$pStrict} { return "" }
        error "$pMethod 回 NULL，但它的 DboState 讀不到 OK（${lErr}），無法確認是不是走完了 -- 中止"
    }
    if {$lOk == 1} { return "" }

    set lCode ""
    catch {set lCode [$pSt Code]}
    set lIsInt [string is integer -strict $lCode]
    if {$lIsInt && $lCode == $ENDCODE} { return "" }

    set lMsg ""
    catch {
        set lB [DboTclHelper_sMakeCString]
        $pSt Message $lB
        set lMsg [DboTclHelper_sGetConstCharPtr $lB]
    }
    if {!$lIsInt && ([string match "*ORDBDLL-$ENDCODE*" $lMsg]
                     || [string match "*At normal end of iteration*" $lMsg])} {
        return ""
    }
    error "$pMethod 回 NULL，而它的 DboState 說這一步失敗（OK=$lOk Code=$lCode Message: ${lMsg}）-- 走訪不完整，中止"
}

proc ::pgf::needIter {pIt pMethod} {
    if {![::pgf::isObj $pIt]} { error "$pMethod 沒有回傳 iterator -- 中止" }
}

# 走訪 pDesign 的每個 schematic 與每一頁。回傳 {截斷旗標 清單}，清單每筆是
# {schematic物件 頁物件 schematic名稱 頁名}。走訪失敗、名稱讀不到或是空的都報錯。
# pCountVar 是呼叫端的計數變數，超過 pGuard 就停下並把截斷旗標設成 1。
# iterator 與 DboState 在每一條路徑上都剛好刪一次。
proc ::pgf::pages {pDesign pGuard pStrict pCountVar} {
    upvar 1 $pCountVar lN
    set lOut   {}
    set lTrunc 0
    set lVst   [DboState]
    set lVit   ""
    set lCode [catch {
        # NewViewsIter 有 overload；帶 IterDefs_SCHEMATICS 才只拿 schematic view。
        # 帶了篩選，清單裡就只該有 schematic，轉不出來是讀取失敗；沒帶時才會混進
        # 其他種類的 view，那些照樣略過。
        set lFiltered [info exists ::IterDefs_SCHEMATICS]
        if {$lFiltered} {
            set lVit [$pDesign NewViewsIter $lVst $::IterDefs_SCHEMATICS]
        } else {
            set lVit [$pDesign NewViewsIter $lVst]
        }
        ::pgf::needIter $lVit NewViewsIter

        while {1} {
            if {[incr lN] > $pGuard} { set lTrunc 1 ; break }
            set lV [::pgf::advance $lVit NextView $lVst $pStrict]
            if {$lV eq ""} { break }

            set lSch [DboViewToDboSchematic $lV]
            if {![::pgf::isObj $lSch]} {
                if {!$lFiltered} { continue }
                error "DboViewToDboSchematic 沒有回傳 schematic，但這份清單只該有 schematic view -- 走訪不完整，中止"
            }
            set lSchName [::pgf::getName $lSch " schematic "]

            set lPst [DboState]
            set lPit ""
            set lInner [catch {
                set lPit [$lSch NewPagesIter $lPst]
                ::pgf::needIter $lPit NewPagesIter
                while {1} {
                    if {[incr lN] > $pGuard} { set lTrunc 1 ; break }
                    set lPg [::pgf::advance $lPit NextPage $lPst $pStrict]
                    if {$lPg eq ""} { break }
                    set lName [::pgf::getName $lPg " schematic $lSchName 其中一頁"]
                    lappend lOut [list $lSch $lPg $lSchName $lName]
                }
            } lErr]
            if {[::pgf::isObj $lPit]} { catch {delete_DboSchematicPagesIter $lPit} }
            catch {$lPst -delete}
            if {$lInner} { error $lErr }
            if {$lTrunc} { break }
        }
    } lErr]
    if {[::pgf::isObj $lVit]} { catch {delete_DboLibViewsIter $lVit} }
    catch {$lVst -delete}
    if {$lCode} { return -code error $lErr }
    return [list $lTrunc $lOut]
}

# --- 掃描 -------------------------------------------------------------------
# 掃 pDesign 並把結果留在 ::pgf::rows，每列是 {schematic page match}。回傳頁數。
proc ::pgf::scan {pDesign pPat pGuard pStrict} {
    variable used
    variable rows
    variable trunc
    variable dsn

    set used  $pPat
    set rows  {}
    set trunc 0
    set dsn   ""

    set dsn [::pgf::getName $pDesign "設計"]
    set lN  0
    lassign [::pgf::pages $pDesign $pGuard $pStrict lN] trunc lPages
    foreach lP $lPages {
        lassign $lP lSchH lPgH lSchN lPgN
        lappend rows [list $lSchN $lPgN [regexp -- $pPat $lPgN]]
    }
    return [llength $rows]
}

# 回傳掃到的頁數；結果留在 ::pgf::rows。
proc ::pgf::collect {args} {
    variable GUARD

    set lPat ""
    set lGuard $GUARD
    ::pgf::needPairs $args
    foreach {lK lV} $args {
        switch -- $lK {
            -pattern { set lPat $lV }
            -guard   { set lGuard [::pgf::needPosInt $lK $lV] }
            default  { error "unknown option '$lK' (want -pattern or -guard)" }
        }
    }
    ::pgf::needPattern $lPat

    set lCode [catch {::pgf::scan [::pgf::design] $lPat $lGuard 0} lRes]
    ::pgf::release
    if {$lCode} { return -code error $lRes }
    return $lRes
}

# --- 取結果 -----------------------------------------------------------------
proc ::pgf::keep {} {
    variable rows
    set lOut {}
    foreach lR $rows { if {[lindex $lR 2]} { lappend lOut [lindex $lR 1] } }
    return $lOut
}

proc ::pgf::drop {} {
    variable rows
    set lOut {}
    foreach lR $rows { if {![lindex $lR 2]} { lappend lOut [lindex $lR 1] } }
    return $lOut
}

proc ::pgf::report {} {
    variable rows
    variable used
    variable trunc
    variable dsn

    set lK [::pgf::keep]
    set lD [::pgf::drop]

    set lOut {}
    lappend lOut "design  : $dsn"
    lappend lOut "pattern : $used"
    lappend lOut "pages   : [llength $rows]    keep: [llength $lK]    drop: [llength $lD]"
    if {$trunc} {
        lappend lOut "WARNING : GUARD 上限觸發，以下清單是「截斷」的，不是全部"
    }
    lappend lOut ""
    lappend lOut "KEEP ([llength $lK])"
    foreach lR $rows {
        if {[lindex $lR 2]} {
            lappend lOut [format "  + %-12s %s" [lindex $lR 0] [lindex $lR 1]]
        }
    }
    lappend lOut ""
    lappend lOut "DROP ([llength $lD])"
    foreach lR $rows {
        if {![lindex $lR 2]} {
            lappend lOut [format "  - %-12s %s" [lindex $lR 0] [lindex $lR 1]]
        }
    }
    return [join $lOut \n]
}

# --- CSV --------------------------------------------------------------------
proc ::pgf::q {pS} {
    if {[string match {*[",]*} $pS]} {
        return "\"[string map [list \" \"\"] $pS]\""
    }
    return $pS
}

proc ::pgf::csv {pPath} {
    variable rows
    set lFh [open $pPath w]
    puts $lFh "schematic,page,keep"
    foreach lR $rows {
        puts $lFh "[::pgf::q [lindex $lR 0]],[::pgf::q [lindex $lR 1]],[lindex $lR 2]"
    }
    close $lFh
    return $pPath
}

# --- 內容統計（驗收用，唯讀）------------------------------------------------
# 回傳每一頁的 {頁名 零件數 wire數}。刪頁前後拿它比對「保留的頁有沒有被動到」，
# 比只看頁數強得多 —— 頁數對不代表頁的內容沒壞。
#
# 只有完整的結果才回傳。撞到次數上限、iterator 建立失敗、走訪沒有正常結束都報錯：
# 少算的數字拿去比對，會把壞掉的頁看成好的，或把好的頁看成壞的。
proc ::pgf::pagestats {{pGuard 500000}} {
    set lCode [catch {
        set lN 0
        lassign [::pgf::pages [::pgf::design] $pGuard 1 lN] lTrunc lPages
        if {$lTrunc} { error "GUARD 上限 $pGuard 觸發，統計不完整 -- 中止" }
        set lOut {}
        foreach lP $lPages {
            lassign $lP lSchH lPgH lSchN lPgN
            if {[catch {
                set lParts [::pgf::count $lPgH NewPartInstsIter NextPartInst \
                                delete_DboPagePartInstsIter $pGuard lN]
                set lWires [::pgf::count $lPgH NewWiresIter NextWire \
                                delete_DboPageWiresIter $pGuard lN]
            } lErr]} {
                error "頁 ${lPgN}（schematic ${lSchN}）：$lErr"
            }
            lappend lOut [list $lPgN $lParts $lWires]
        }
        lsort $lOut
    } lRes]
    ::pgf::release
    if {$lCode} { return -code error $lRes }
    return $lRes
}

# 數一頁裡的零件或 wire。數不完就報錯，不回傳少算的數字。
proc ::pgf::count {pPage pNew pNext pDelete pGuard pCountVar} {
    upvar 1 $pCountVar lN
    set lSt   [DboState]
    set lIt   ""
    set lHave 0
    set lCode [catch {
        set lIt [$pPage $pNew $lSt]
        ::pgf::needIter $lIt $pNew
        while {1} {
            if {[incr lN] > $pGuard} { error "GUARD 上限 $pGuard 觸發，統計不完整 -- 中止" }
            if {[::pgf::advance $lIt $pNext $lSt 1] eq ""} { break }
            incr lHave
        }
    } lErr]
    if {[::pgf::isObj $lIt]} { catch {$pDelete $lIt} }
    catch {$lSt -delete}
    if {$lCode} { return -code error $lErr }
    return $lHave
}

# --- 刪除（唯一會改設計的部分）----------------------------------------------
#
# 批次刪頁可以用，條件是先把頁面視窗全部關掉。2026-09-01 在一份設計的複本上
# （Capture 17.2）端到端驗收過：不符合 pattern 的頁全刪、存檔後從磁碟重讀，保留頁的
# 零件數與 wire 數和原檔逐頁相同。完整流程見 capture_cookbook topic='pagedelete'。
#
# ☠ 有兩個互不相干的原因會讓 Capture 當掉：
#
#   1. 頁面視窗還開著就刪那一頁。DeletePage 回 OK=1、request 也正常返回，然後
#      Capture 才死，所以「刪完有回覆」不是證據。
#   2. 同一個行程裡有腳本呼叫過 DboTclHelper_sDeleteCString，之後任何
#      sReleaseAllCreatedPtrs 都會 double free。這跟刪頁無關，但崩潰會發生在後面
#      某個無辜的唯讀呼叫上，很容易被誤診成 DeletePage 的錯（見上方「名稱」一節）。
#
# 不要拿掉「不呼叫 SaveDesign」這個設計：改動只在記憶體裡，Capture 當掉或不存檔
# 關閉，磁碟上的 .DSN 都不會變。
#
# dry run（-commit 0，預設）只讀不寫。

# ::pgf::prune 把「不符合 pattern」的頁刪掉。-pattern 必填（沒有預設值，空字串
# 拒絕）。預設是 DRY RUN，不加 -commit 1 就只會列出要刪什麼。
#
#     ::pgf::prune -pattern {^KEEP_}                                 ;# dry run，看清單
#     ::pgf::prune -pattern {^KEEP_} -design {<路徑>} -commit 1 -limit 1 ;# 只真的刪第一頁，當試刪
#     ::pgf::prune -pattern {^KEEP_} -design {<路徑>} -commit 1          ;# 全刪
#
# 刻意不呼叫 SaveDesign：刪完之後設計是「已改、未存檔」。關掉設計不存，會回到上次
# 存檔的內容，執行前還沒存的修改也會一起不見。確認結果對了再自己 File > Save。
#
# 任何一項成立就報錯，一頁都不刪：
#   * 參數不成對，或 -commit、-mark、-limit、-guard 的值不合（見檔頭）
#   * -commit 1 沒帶 -design，或 -design 和作用中的設計不同
#   * 走訪沒有正常結束，或 GUARD 上限觸發（掃描不完整）-- 不知道全貌就不刪
#   * 設計、schematic 或頁的名稱讀不到或是空的
#   * pattern 一頁都沒比中 -- 這通常是 regex 打錯，照做會把整份設計清空
#   * IsSchematicViewActive 不是 0，或查詢失敗
# 刪除是在 iterator 關掉之後才做的，不邊走邊刪，避免 handle 失效。
#
# DeletePage 拋錯，或它回的結果讀不到，就不知道那一頁刪了沒有（結果不明）：不再刪
# 後面的頁，那個 schematic 照樣標記為已修改（-mark 0 時不標記；標記失敗不會回報），
# 重掃後寫出那一頁已消失或仍在，最後以錯誤結束。DboState 明確說 OK=0 的算 FAILED，
# 會繼續刪下一頁。
#
# 刪完會用同一個設計物件重掃一次，核對該留下的頁名都還在。核對不過、重掃失敗或有
# 結果不明的頁就報錯，這時不要存檔。
proc ::pgf::prune {args} {
    variable GUARD

    set lPat    ""
    set lWant   ""
    set lGuard  $GUARD
    set lCommit 0
    set lLimit  0   ;# 內部用：0 是不限；自己給的 -limit 至少是 1
    set lMark   1
    ::pgf::needPairs $args
    foreach {lK lV} $args {
        switch -- $lK {
            -pattern { set lPat $lV }
            -design  { set lWant $lV }
            -guard   { set lGuard [::pgf::needPosInt $lK $lV] }
            -commit  { set lCommit [::pgf::needFlag $lK $lV] }
            -limit   { set lLimit [::pgf::needPosInt $lK $lV] }
            -mark    { set lMark [::pgf::needFlag $lK $lV] }
            default  { error "unknown option '$lK' (want -pattern/-design/-guard/-commit/-limit/-mark)" }
        }
    }
    ::pgf::needPattern $lPat
    ::pgf::needDesign $lCommit $lWant

    set lCode [catch {
        ::pgf::pruneRun $lPat $lWant $lGuard $lCommit $lLimit $lMark
    } lRes]
    ::pgf::release
    if {$lCode} { return -code error $lRes }
    return $lRes
}

proc ::pgf::pruneRun {pPat pWant pGuard pCommit pLimit pMark} {
    ::pgf::needDesign $pCommit $pWant

    # 設計只查這一次。之後的刪除與重掃都用同一個物件，不受焦點切換影響。
    set lD     [::pgf::design]
    set lDName [::pgf::getName $lD "設計"]
    if {[string trim $pWant] ne "" && ![::pgf::sameDesign $lDName $pWant]} {
        error "-design 和作用中的設計不同 -- 拒絕執行\n  -design : $pWant\n  作用中  : $lDName"
    }

    # --- 第一趟：只收集，不刪 ---------------------------------------------
    set lN 0
    lassign [::pgf::pages $lD $pGuard 1 lN] lTrunc lPages
    if {$lTrunc} {
        error "GUARD 上限觸發，掃描不完整 -- 拒絕刪除"
    }
    set lHits  {}
    set lKeepN 0
    foreach lP $lPages {
        if {[regexp -- $pPat [lindex $lP 3]]} { incr lKeepN } else { lappend lHits $lP }
    }
    if {$lKeepN == 0} {
        error "pattern '$pPat' 一頁都沒比中 -- 拒絕刪除（否則整份設計會被清空）"
    }

    # ☠ view 開著就拒絕。live 2026-09-01：把某一頁的 view 用 OPage 開起來
    # （IsSchematicViewActive=1）再對「那一頁」DeletePage，呼叫回 OK=1、request 也
    # 正常返回，**然後 Capture 就死了**。查不到答案時也拒絕，不當成沒有開著。
    #
    # ⚠ 這個檢查只看得到「作用中」的 view，看不到「開著但不在前景」的 view，
    # 所以它是護欄不是保證。安全的做法是先 Window > Close All，或從行程外面
    # 對每個 schematic MDI child 送 WM_CLOSE 並輪詢到真的關完（見 cookbook gui）。
    if {$pCommit} {
        if {[catch {set lVA [IsSchematicViewActive]} lErr]} {
            error "IsSchematicViewActive 查詢失敗（${lErr}），無法確認頁面視窗是否已關閉 -- 拒絕刪除。"
        }
        if {$lVA ne "0"} {
            error "IsSchematicViewActive 回 '$lVA'，不是 0：有 schematic view 是作用中的，或無法確認 --\
                   拒絕刪除。對「view 還開著」的頁做 DeletePage 會讓 Capture 當掉\
                   （live 2026-09-01 實測）。請先 Window > Close All 把所有頁面\
                   視窗關掉再執行。"
        }
    }

    set lTargets $lHits
    if {$pLimit > 0 && [llength $lTargets] > $pLimit} {
        set lTargets [lrange $lTargets 0 [expr {$pLimit - 1}]]
    }

    set lOut {}
    lappend lOut "design    : $lDName"
    lappend lOut "pattern   : $pPat"
    lappend lOut "keep      : $lKeepN"
    lappend lOut "candidate : [llength $lHits]"
    if {$pLimit > 0} {
        lappend lOut "limit     : ${pLimit}（本次只處理前 $pLimit 頁）"
    }
    if {$pCommit} {
        lappend lOut "mode      : COMMIT -- 真的刪，但不存檔"
    } else {
        lappend lOut "mode      : DRY RUN -- 只列不刪"
    }
    lappend lOut ""

    if {!$pCommit} {
        foreach lT $lTargets {
            lappend lOut [format "  would delete  %-12s %s" [lindex $lT 2] [lindex $lT 3]]
        }
        lappend lOut ""
        lappend lOut "（dry run，設計沒有被動到。要真的刪加 -design <上面的路徑> -commit 1）"
        return [join $lOut \n]
    }

    # 重掃時每個 {schematic 頁名} 至少要有 lMust 筆；結果不明的頁（lMay）可有可無。
    array set lMust {}
    array set lMay  {}
    foreach lP $lPages { incr lMust([list [lindex $lP 2] [lindex $lP 3]]) }

    # --- 第二趟：iterator 已經關掉了，這時候才動手 -------------------------
    set lOk     0
    set lFail   0
    set lDone   0
    set lMarkOn {}
    set lUnsure {}   ;# 結果不明的那一頁：{schematic名稱 頁名}，最多一筆
    foreach lT $lTargets {
        incr lDone
        lassign $lT lSchH lPgH lSchN lPgN
        set lKey [list $lSchN $lPgN]
        incr lMust($lKey) -1
        set lWhy  ""
        set lTold 0   ;# 1：DboState 明確說 OK=0
        if {[catch {set lR [$lSchH DeletePage $lPgH]} lE]} {
            # 前面一定要有字：錯誤訊息可能是空的，lWhy 空著會被當成刪除成功
            set lWhy "DeletePage: $lE"
        } elseif {[catch {set lStat [$lR OK]} lE]} {
            # 讀不到結果不算成功：不知道刪了沒有
            set lWhy "DeletePage 的 DboState 讀不到（${lE}）"
        } elseif {$lStat ne "1"} {
            set lWhy  "DboState OK=$lStat"
            set lTold [expr {$lStat eq "0"}]
        }
        if {$lWhy ne "" && !$lTold} {
            # 這一頁可能已經刪了，所以 schematic 也要標記，後面的頁不再動
            incr lMay($lKey)
            set lUnsure $lKey
            if {[lsearch -exact $lMarkOn $lSchH] < 0} { lappend lMarkOn $lSchH }
            lappend lOut [format "  UNKNOWN       %-12s %s  -- %s" $lSchN $lPgN $lWhy]
            break
        }
        if {$lWhy ne ""} {
            incr lFail
            incr lMay($lKey)
            lappend lOut [format "  FAILED        %-12s %s  -- %s" $lSchN $lPgN $lWhy]
            continue
        }
        incr lOk
        if {[lsearch -exact $lMarkOn $lSchH] < 0} { lappend lMarkOn $lSchH }
        lappend lOut [format "  deleted       %-12s %s" $lSchN $lPgN]
    }

    # 只標記刪過頁的 schematic，包括結果不明的；-mark 0 時一個都不標記。標記失敗
    # 只會略過，不會回報
    if {$pMark} {
        foreach lS $lMarkOn { catch {$lS MarkModified} }
    }

    lappend lOut ""
    lappend lOut "deleted   : $lOk    failed: $lFail"
    if {[llength $lUnsure]} {
        lappend lOut "unknown   : 1（結果不明，沒有再刪後面的 [expr {[llength $lTargets] - $lDone}] 頁）"
    }

    # --- 驗收：重掃同一份設計，核對頁名 -----------------------------------
    variable rows
    variable trunc
    set lBad {}
    set lFate "重掃沒有完成，查不出來"
    if {[catch {::pgf::scan $lD $pPat $pGuard 1} lNow]} {
        lappend lBad "重掃失敗：$lNow"
        set lNow "?"
    } elseif {$trunc} {
        lappend lBad "重掃時 GUARD 上限觸發，結果不完整"
    } else {
        array set lSeen {}
        foreach lR $rows { incr lSeen([list [lindex $lR 0] [lindex $lR 1]]) }
        foreach lKey [lsort -unique [concat [array names lMust] [array names lSeen]]] {
            set lMin [expr {[info exists lMust($lKey)] ? $lMust($lKey) : 0}]
            set lMax [expr {$lMin + ([info exists lMay($lKey)] ? $lMay($lKey) : 0)}]
            set lHas [expr {[info exists lSeen($lKey)] ? $lSeen($lKey) : 0}]
            if {$lHas < $lMin} {
                lappend lBad "該留下的頁不見了：[lindex $lKey 0] / [lindex $lKey 1]"
            } elseif {$lHas > $lMax} {
                lappend lBad "多出不該有的頁：[lindex $lKey 0] / [lindex $lKey 1]"
            }
            if {$lKey eq $lUnsure} { set lFate [expr {$lHas > $lMin ? "仍在" : "已消失"}] }
        }
    }
    lappend lOut "pages now : ${lNow}（重新掃描的結果，不是算出來的）"

    if {[llength $lUnsure]} {
        lappend lOut "unknown   : [lindex $lUnsure 0] / [lindex $lUnsure 1] -- 重掃的結果：$lFate"
    }

    set lBack "關掉設計不存，會回到上次存檔的內容，執行前還沒存的修改也會一起不見"
    if {[llength $lBad]} {
        error "刪頁後的核對沒有通過 -- 不要存檔。$lBack\n\
               [join $lBad "\n "]\n\n[join $lOut \n]"
    }
    if {[llength $lUnsure]} {
        error "有一頁的刪除結果不明 -- 不要存檔。$lBack\n\
               [lindex $lUnsure 0] / [lindex $lUnsure 1]：$lFate\n\n[join $lOut \n]"
    }
    lappend lOut "NOTE      : 尚未存檔。滿意再 File > Save；不滿意就不要存：${lBack}。"
    return [join $lOut \n]
}

# --- 一鍵 -------------------------------------------------------------------
proc ::pgf::main {pPattern} {
    ::pgf::collect -pattern $pPattern
    return [::pgf::report]
}
