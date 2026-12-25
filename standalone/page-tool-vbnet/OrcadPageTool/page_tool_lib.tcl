
namespace eval ::pp {}

proc ::pp::session {} {
    if {![info exists ::DboSession_s_pDboSession]} { error "no Capture session global" }
    set lS $::DboSession_s_pDboSession
    catch {DboSession -this $lS}
    return $lS
}

# 指名取設計，不依賴 active design。頁面是 active MDI child 時 GetActiveDesign
# 回 NULL；崩潰後重開會非同步載回先前開過的設計，active 可能在開完目標檔之後
# 才飄到別份去，而 SaveDesign 照樣回 OK=1。pWant 給定時只照名字找，找不到就報錯。
proc ::pp::design {pSt {pWant ""}} {
    set lS [::pp::session]

    if {$pWant ne ""} {
        set lWant [string tolower [string map {\\ /} $pWant]]
        set lSeen {}
        if {![catch {set lIt [$lS NewDesignsIter $pSt]}]} {
            set lN 0
            while {[incr lN] <= 500} {
                set lD [$lIt NextDesign $pSt]
                if {$lD eq "NULL" || $lD eq ""} { break }
                set lNm [::pp::str $lD GetName]
                lappend lSeen $lNm
                if {[string tolower [string map {\\ /} $lNm]] eq $lWant} {
                    catch {delete_DboSessionDesignsIter $lIt}
                    return $lD
                }
            }
            catch {delete_DboSessionDesignsIter $lIt}
        }
        error "target design not open: $pWant (open designs: [join $lSeen {, }])"
    }

    if {![catch {set lD [$lS GetActiveDesign]}] && $lD ne "NULL" && $lD ne ""} { return $lD }
    if {![catch {set lD [GetActivePMDesign]}] && $lD ne "NULL" && $lD ne ""} { return $lD }
    set lFirst ""
    if {![catch {set lIt [$lS NewDesignsIter $pSt]}]} {
        set lN 0
        while {[incr lN] <= 200} {
            set lD [$lIt NextDesign $pSt]
            if {$lD eq "NULL" || $lD eq ""} { break }
            if {$lFirst eq ""} { set lFirst $lD }
        }
        catch {delete_DboSessionDesignsIter $lIt}
    }
    if {$lFirst ne ""} { return $lFirst }
    error "no design open"
}

# 字串 getter 寫進 buffer 再取出。不個別釋放，sDeleteCString 會讓之後的
# sReleaseAllCreatedPtrs double free；統一交給 ::pp::release。
proc ::pp::str {pObj pMethod} {
    set lB [DboTclHelper_sMakeCString]
    set lV ""
    catch { $pObj $pMethod $lB ; set lV [DboTclHelper_sGetConstCharPtr $lB] }
    return $lV
}
proc ::pp::release {} { catch {DboTclHelper_sReleaseAllCreatedPtrs} }

proc ::pp::isObj {pObj} { return [expr {$pObj ne "NULL" && $pObj ne ""}] }

# 取目標設計，DboState 用完就刪。
proc ::pp::target {pWant} {
    set lSt [DboState]
    set lCode [catch {::pp::design $lSt $pWant} lD]
    catch {$lSt -delete}
    if {$lCode} { return -code error $lD }
    return $lD
}

# schematic 與頁的名稱。讀不到或是空的就報錯，不回空字串：空字串比不中 pattern，
# 該保留的頁就會被列進刪除清單。
proc ::pp::name {pObj pWhat} {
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
    return $lV
}

# iterator 往前一步。回傳物件；正常走完回空字串；其他情況報錯。
# 回 NULL 有兩種意思：走完了，或這一步失敗了。Capture 17.2 連正常走完都會寫 OK=0、
# Code=1022（訊息是 At normal end of iteration），所以要看代碼：
#   * OK=1，或 Code 是 1022  -> 正常走完
#   * 讀不到 Code            -> 改比對訊息裡的 ORDBDLL-1022 或 At normal end of iteration
#   * 其他代碼、OK 讀不到    -> 報錯
# 1022 只在 17.2 量過；別的版本若用別的代碼會在這裡報錯，不會拿半份清單去刪。
# 每個 iterator 都要用自己的 DboState，不然裡層留下的 1022 會蓋掉外層真正的失敗。
proc ::pp::advance {pIt pMethod pSt} {
    set lObj [$pIt $pMethod $pSt]
    if {[::pp::isObj $lObj]} { return $lObj }
    if {[catch {set lOk [$pSt OK]} lErr]} {
        error "$pMethod 回 NULL，但它的 DboState 讀不到 OK（${lErr}），無法確認是不是走完了 -- 中止"
    }
    if {$lOk == 1} { return "" }
    set lCode ""
    catch {set lCode [$pSt Code]}
    set lIsInt [string is integer -strict $lCode]
    if {$lIsInt && $lCode == 1022} { return "" }
    set lMsg ""
    catch {
        set lB [DboTclHelper_sMakeCString]
        $pSt Message $lB
        set lMsg [DboTclHelper_sGetConstCharPtr $lB]
    }
    if {!$lIsInt && ([string match "*ORDBDLL-1022*" $lMsg]
                     || [string match "*At normal end of iteration*" $lMsg])} {
        return ""
    }
    error "$pMethod 回 NULL，而它的 DboState 說這一步失敗（OK=$lOk Code=$lCode Message: ${lMsg}）-- 走訪不完整，中止"
}

proc ::pp::needIter {pIt pMethod} {
    if {![::pp::isObj $pIt]} { error "$pMethod 沒有回傳 iterator -- 中止" }
}

# 走訪每個 schematic 與每一頁，回傳 {schematic物件 頁物件 schematic名稱 頁名} 的清單。
# 走訪失敗、名稱讀不到、撞到次數上限都報錯。iterator 與 DboState 都剛好刪一次。
proc ::pp::pages {pDesign pGuard pCountVar} {
    upvar 1 $pCountVar lN
    set lOut {}
    set lVst [DboState]
    set lVit ""
    set lCode [catch {
        # 帶了 IterDefs_SCHEMATICS，清單裡就只該有 schematic，轉不出來是讀取失敗；
        # 沒帶時才會混進其他種類的 view，那些照樣略過。
        set lFiltered [info exists ::IterDefs_SCHEMATICS]
        if {$lFiltered} {
            set lVit [$pDesign NewViewsIter $lVst $::IterDefs_SCHEMATICS]
        } else {
            set lVit [$pDesign NewViewsIter $lVst]
        }
        ::pp::needIter $lVit NewViewsIter
        while {1} {
            if {[incr lN] > $pGuard} { error "guard limit hit -- scan incomplete" }
            set lV [::pp::advance $lVit NextView $lVst]
            if {$lV eq ""} { break }
            set lSch [DboViewToDboSchematic $lV]
            if {![::pp::isObj $lSch]} {
                if {!$lFiltered} { continue }
                error "DboViewToDboSchematic 沒有回傳 schematic，但這份清單只該有 schematic view -- 走訪不完整，中止"
            }
            set lSchName [::pp::name $lSch " schematic "]
            set lPst [DboState]
            set lPit ""
            set lInner [catch {
                set lPit [$lSch NewPagesIter $lPst]
                ::pp::needIter $lPit NewPagesIter
                while {1} {
                    if {[incr lN] > $pGuard} { error "guard limit hit -- scan incomplete" }
                    set lPg [::pp::advance $lPit NextPage $lPst]
                    if {$lPg eq ""} { break }
                    lappend lOut [list $lSch $lPg $lSchName [::pp::name $lPg " schematic ${lSchName} 其中一頁"]]
                }
            } lErr]
            if {[::pp::isObj $lPit]} { catch {delete_DboSchematicPagesIter $lPit} }
            catch {$lPst -delete}
            if {$lInner} { error $lErr }
        }
    } lErr]
    if {[::pp::isObj $lVit]} { catch {delete_DboLibViewsIter $lVit} }
    catch {$lVst -delete}
    if {$lCode} { return -code error $lErr }
    return $lOut
}

# 數一頁裡的零件或 wire。數不完就報錯，不回少算的數字。
proc ::pp::count {pPage pNew pNext pDelete pGuard pCountVar} {
    upvar 1 $pCountVar lN
    set lSt [DboState]
    set lIt ""
    set lHave 0
    set lCode [catch {
        set lIt [$pPage $pNew $lSt]
        ::pp::needIter $lIt $pNew
        while {1} {
            if {[incr lN] > $pGuard} { error "guard limit hit -- count incomplete" }
            if {[::pp::advance $lIt $pNext $lSt] eq ""} { break }
            incr lHave
        }
    } lErr]
    if {[::pp::isObj $lIt]} { catch {$pDelete $lIt} }
    catch {$lSt -delete}
    if {$lCode} { return -code error $lErr }
    return $lHave
}

# 每頁一行：schematic、頁名、零件數、wire 數、符不符合 pattern。只有完整的結果才回傳。
proc ::pp::scan {pPat pWithStats {pWant ""} {pGuard 2000000}} {
    set lSep "\x1f"
    set lOut {}
    set lCode [catch {
        set lN 0
        foreach lP [::pp::pages [::pp::target $pWant] $pGuard lN] {
            lassign $lP lSchH lPgH lSchN lPgN
            set lParts -1
            set lWires -1
            if {$pWithStats} {
                if {[catch {
                    set lParts [::pp::count $lPgH NewPartInstsIter NextPartInst delete_DboPagePartInstsIter $pGuard lN]
                    set lWires [::pp::count $lPgH NewWiresIter NextWire delete_DboPageWiresIter $pGuard lN]
                } lWhy]} {
                    error "頁 ${lPgN}（schematic ${lSchN}）：${lWhy}"
                }
            }
            lappend lOut "$lSchN$lSep$lPgN$lSep$lParts$lSep$lWires$lSep[regexp -- $pPat $lPgN]"
        }
    } lErr]
    ::pp::release
    if {$lCode} { return -code error $lErr }
    return [join $lOut "\n"]
}

proc ::pp::prune {pPat {pWant ""}} {
    set lSep "\x1f"
    if {[catch {set lVA [IsSchematicViewActive]} lErr]} {
        error "IsSchematicViewActive 查詢失敗（${lErr}），無法確認頁面視窗是否已關閉 -- 拒絕刪除"
    }
    if {$lVA ne "0"} {
        error "IsSchematicViewActive 回 '$lVA'，不是 0：有 schematic view 是作用中的，或無法確認 -- 拒絕刪除（對 view 開著的頁做 DeletePage 會讓 Capture 當掉）"
    }
    set lHits {}
    set lKeep 0
    set lCode [catch {
        set lN 0
        foreach lP [::pp::pages [::pp::target $pWant] 200000 lN] {
            if {[regexp -- $pPat [lindex $lP 3]]} { incr lKeep } else { lappend lHits $lP }
        }
    } lErr]
    if {$lCode} { ::pp::release ; return -code error $lErr }
    if {$lKeep == 0} {
        ::pp::release
        error "pattern '$pPat' 一頁都沒比中 -- 拒絕刪除（否則整份設計會被清空）"
    }
    # 分兩趟，iterator 關掉之後才動手刪，不邊走邊刪。
    # DeletePage 的結果讀不到不算成功：不知道刪了沒有。
    set lOk 0
    set lFail 0
    set lMsg {}
    set lMarkOn {}
    foreach lT $lHits {
        lassign $lT lSchH lPgH lSchN lPgN
        set lWhy ""
        if {[catch {set lR [$lSchH DeletePage $lPgH]} lE]} {
            set lWhy "DeletePage: $lE"
        } elseif {[catch {set lS [$lR OK]} lE]} {
            set lWhy "DeletePage 的 DboState 讀不到（${lE}）"
        } elseif {$lS ne "1"} {
            set lWhy "DboState OK=$lS"
        }
        if {$lWhy ne ""} {
            incr lFail
            lappend lMsg "FAILED ${lPgN}: $lWhy"
            continue
        }
        incr lOk
        if {[lsearch -exact $lMarkOn $lSchH] < 0} { lappend lMarkOn $lSchH }
    }
    # 只標記真的刪過頁的 schematic
    foreach lS $lMarkOn { catch {$lS MarkModified} }
    ::pp::release
    return "$lOk$lSep$lFail$lSep[join $lMsg { | }]"
}

proc ::pp::save {{pWant ""}} {
    set lS  [::pp::session]
    set lSt [DboState]
    set lD  [::pp::design $lSt $pWant]
    set lK1 "?" ; set lK2 "?"
    if {[catch {set lR1 [$lS MarkAllLibForSave $lD]} e1]} { set lK1 "ERR:$e1" } else { catch {set lK1 [$lR1 OK]} }
    if {[catch {set lR2 [$lS SaveDesign $lD]} e2]}         { set lK2 "ERR:$e2" } else { catch {set lK2 [$lR2 OK]} }
    catch {$lSt -delete}
    ::pp::release
    return "$lK1\x1f$lK2"
}

proc ::pp::whichdesign {} {
    set lSt [DboState]
    set lN ""
    catch { set lN [::pp::str [::pp::design $lSt] GetName] }
    catch {$lSt -delete}
    ::pp::release
    return $lN
}
