/* fpgen.il -- footprint builder helpers for Allegro 17.2 symbol editor (headless). Units: millimeters. */

/* Switch the new symbol drawing to mm (accuracy 4) and widen extents. Inputs: none. Returns: t */
defun( fpInit ()
    prog( ()
        axlDBChangeDesignUnits("millimeters" 4)
        axlDBChangeDesignExtents(list(-60.0:-60.0 60.0:60.0))
        axlLayerCreateNonConductor("PACKAGE GEOMETRY/DIMENSION")
        return(t)
    )
)

/* Create a rectangular SMD padstack (mask +0.05 per side, paste = copper) and write <name>.pad. Inputs: name (string), w h (float, mm). Returns: t or nil */
defun( fpPad (name w h)
    prog( (_pads _r _fig)
        _fig = if( abs(w - h) < 0.0001 then 'SQUARE else 'RECTANGLE )
        _pads = list(
            make_axlPadStackPad(?layer "TOP" ?type 'REGULAR ?figure _fig ?figureSize w:h)
            make_axlPadStackPad(?layer "SOLDERMASK_TOP" ?type 'REGULAR ?figure _fig ?figureSize (w + 0.1):(h + 0.1))
            make_axlPadStackPad(?layer "PASTEMASK_TOP" ?type 'REGULAR ?figure _fig ?figureSize w:h))
        _r = axlDBCreatePadStack(name nil _pads t)
        fpLog(sprintf(nil "pad %s %g x %g -> %L" name float(w) float(h) if(_r t nil)))
        axlPadstackToDisk(name)
        return(if(_r t nil))
    )
)

/* Padstack with explicit mask and paste sizes (e.g. solder-mask-defined thermal pad). Inputs: name, w h (copper), mw mh (mask), pw ph (paste). Returns: t or nil */
defun( fpPadEx (name w h mw mh pw ph)
    prog( (_pads _r)
        _pads = list(
            make_axlPadStackPad(?layer "TOP" ?type 'REGULAR ?figure if(abs(w - h) < 0.0001 'SQUARE 'RECTANGLE) ?figureSize w:h)
            make_axlPadStackPad(?layer "SOLDERMASK_TOP" ?type 'REGULAR ?figure if(abs(mw - mh) < 0.0001 'SQUARE 'RECTANGLE) ?figureSize mw:mh)
            make_axlPadStackPad(?layer "PASTEMASK_TOP" ?type 'REGULAR ?figure if(abs(pw - ph) < 0.0001 'SQUARE 'RECTANGLE) ?figureSize pw:ph))
        _r = axlDBCreatePadStack(name nil _pads t)
        fpLog(sprintf(nil "padEx %s cu %g x %g sm %g x %g pm %g x %g -> %L" name float(w) float(h) float(mw) float(mh) float(pw) float(ph) if(_r t nil)))
        axlPadstackToDisk(name)
        return(if(_r t nil))
    )
)

/* Place one pin. Inputs: ps (string padstack), x y (float), num (string), rot (float deg). Returns: t or nil */
defun( fpPin (ps x y num rot)
    prog( (_pt _r)
        _pt = make_axlPinText(?number num ?offset 0.0:0.0 ?text make_axlTextOrientation(?textBlock "1" ?rotation 0.0 ?mirrored nil ?justify "center"))
        _r = axlDBCreatePin(ps float(x):float(y) _pt float(rot))
        unless( _r fpLog(sprintf(nil "PIN FAIL %s %s" num ps)))
        return(if(_r t nil))
    )
)

/* Polyline on a layer. Inputs: pts (list of x:y), w (float), layer (string). Returns: t or nil */
defun( fpLine (pts w layer)
    prog( (_r)
        _r = axlDBCreateLine(pts float(w) layer)
        unless( _r fpLog(sprintf(nil "LINE FAIL %s" layer)))
        return(if(_r t nil))
    )
)

/* Rectangle (filled or outline) on a layer. Inputs: x1 y1 x2 y2 (float), fill (t/nil), layer (string). Returns: t or nil */
defun( fpRect (x1 y1 x2 y2 fill layer)
    prog( (_r)
        _r = axlDBCreateRectangle(list(float(x1):float(y1) float(x2):float(y2)) fill layer)
        unless( _r fpLog(sprintf(nil "RECT FAIL %s" layer)))
        return(if(_r t nil))
    )
)

/* Text on a layer. Inputs: txt (string), x y (float), blk (string text block), layer (string). Returns: t or nil */
defun( fpText (txt x y blk layer)
    prog( (_r)
        _r = axlDBCreateText(txt float(x):float(y) make_axlTextOrientation(?textBlock blk ?rotation 0.0 ?mirrored nil ?justify "center") layer nil)
        unless( _r fpLog(sprintf(nil "TEXT FAIL %s %s" txt layer)))
        return(if(_r t nil))
    )
)

/* Standard REF/DEV texts and height note. Inputs: rx ry (float silk ref position), note (string). Returns: t */
defun( fpLabels (rx ry note ny)
    prog( ()
        fpText("REF" rx ry "3" "REF DES/SILKSCREEN_TOP")
        fpText("REF" 0.0 0.0 "2" "REF DES/ASSEMBLY_TOP")
        fpText("DEV" 0.0 0.0 "2" "DEVICE TYPE/ASSEMBLY_TOP")
        fpText(note 0.0 ny "2" "PACKAGE GEOMETRY/DIMENSION")
        return(t)
    )
)

/* Append a line to the build log. Inputs: msg (string). Returns: t */
defun( fpLog (msg)
    prog( (_p)
        _p = outfile(fpLogPath "a")
        fprintf(_p "%s\n" msg)
        close(_p)
        return(t)
    )
)

/* Save the drawing and compile the .psm. Inputs: name (string, no extension). Returns: t or nil */
defun( fpFinish (name)
    prog( (_s _c)
        _s = axlSaveDesign(?design name ?noConfirm t)
        _c = axlCompileSymbol(?symbol name ?type "package")
        fpLog(sprintf(nil "finish %s save=%L compile=%L" name _s _c))
        return(if(_c t nil))
    )
)
