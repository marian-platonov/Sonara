/*
 * Image viewer for the documentation pages.
 *
 * Works with the existing markup - no page markup needs to change:
 *   <div class='click-zoom'><label><input type='checkbox' /><img src='...' class="responsive"></label></div>
 *
 * Clicking an image opens it in a full-screen viewer where the user can:
 *   - drag (mouse or touch) to move the image around and see the details
 *   - zoom with the mouse wheel, the + / - buttons, a pinch gesture, or the keyboard (+ / - / 0)
 *   - double-click (or double-tap) to toggle between "fit to screen" and 100%
 *   - close with the X button, the Esc key, or by clicking the dark background
 *
 * Without JavaScript the old CSS-only zoom in styles.css is still used as a fallback.
 */
(function () {
    'use strict';

    var MAX_SCALE = 8;      // maximum zoom relative to the image natural size
    var VISIBLE_MARGIN = 80; // minimum number of image pixels that must stay on screen while panning

    var css = [
        '#zoom-overlay{position:fixed;top:0;left:0;right:0;bottom:0;z-index:10000;background:rgba(0,0,0,.92);display:none;overflow:hidden;}',
        '#zoom-overlay.open{display:block;}',
        '#zoom-stage{position:absolute;top:0;left:0;right:0;bottom:0;overflow:hidden;cursor:grab;touch-action:none;user-select:none;-webkit-user-select:none;}',
        '#zoom-stage.dragging{cursor:grabbing;}',
        '#zoom-img{position:absolute;top:0;left:0;transform-origin:0 0;max-width:none!important;max-height:none!important;margin:0!important;',
        'background:#fff;box-shadow:0 0 24px rgba(0,0,0,.6);user-select:none;-webkit-user-drag:none;will-change:transform;}',
        '#zoom-toolbar{position:absolute;top:10px;right:10px;display:flex;gap:6px;align-items:center;z-index:2;',
        'background:rgba(30,30,30,.9);border:1px solid #555;border-radius:8px;padding:6px 8px;font-family:Segoe UI,Arial,sans-serif;}',
        '#zoom-toolbar button{background:#3a3a3a;color:#eee;border:1px solid #666;border-radius:5px;min-width:34px;height:32px;',
        'font-size:16px;line-height:1;cursor:pointer;padding:0 8px;}',
        '#zoom-toolbar button:hover{background:#4a9eff;border-color:#4a9eff;color:#fff;}',
        '#zoom-toolbar button#zoom-close:hover{background:#d32f2f;border-color:#d32f2f;color:#fff;}',
        '#zoom-level{color:#ddd;font-size:13px;min-width:48px;text-align:center;}',
        '#zoom-hint{position:absolute;left:50%;bottom:12px;transform:translateX(-50%);z-index:2;color:#ccc;font-size:12px;',
        'background:rgba(30,30,30,.85);border-radius:6px;padding:5px 12px;font-family:Segoe UI,Arial,sans-serif;pointer-events:none;',
        'white-space:nowrap;max-width:95vw;overflow:hidden;text-overflow:ellipsis;transition:opacity .6s;}'
    ].join('');

    var overlay, stage, img, levelLabel, hint;
    var natW = 0, natH = 0;
    var scale = 1, fitScale = 1, tx = 0, ty = 0;
    var pointers = {};      // active pointers (pointerId -> {x, y})
    var dragMoved = false;
    var pinchStartDist = 0, pinchStartScale = 1;
    var hintTimer = null;
    var isOpen = false;

    function build() {
        var style = document.createElement('style');
        style.textContent = css;
        document.head.appendChild(style);

        overlay = document.createElement('div');
        overlay.id = 'zoom-overlay';
        overlay.setAttribute('role', 'dialog');
        overlay.setAttribute('aria-modal', 'true');
        overlay.setAttribute('aria-label', 'Image viewer');
        overlay.innerHTML =
            '<div id="zoom-stage"><img id="zoom-img" alt="" draggable="false"></div>' +
            '<div id="zoom-toolbar">' +
            '<button type="button" id="zoom-out" title="Zoom out (-)">&minus;</button>' +
            '<span id="zoom-level">100%</span>' +
            '<button type="button" id="zoom-in" title="Zoom in (+)">+</button>' +
            '<button type="button" id="zoom-fit" title="Fit to screen (0)">Fit</button>' +
            '<button type="button" id="zoom-100" title="Actual size (100%)">100%</button>' +
            '<button type="button" id="zoom-close" title="Close (Esc)">&#x2715;</button>' +
            '</div>' +
            '<div id="zoom-hint">Drag to move &middot; Scroll or pinch to zoom &middot; Double-click to toggle 100% &middot; Esc to close</div>';
        document.body.appendChild(overlay);

        stage = overlay.querySelector('#zoom-stage');
        img = overlay.querySelector('#zoom-img');
        levelLabel = overlay.querySelector('#zoom-level');
        hint = overlay.querySelector('#zoom-hint');

        overlay.querySelector('#zoom-in').addEventListener('click', function () { zoomBy(1.25, viewCenter()); });
        overlay.querySelector('#zoom-out').addEventListener('click', function () { zoomBy(0.8, viewCenter()); });
        overlay.querySelector('#zoom-fit').addEventListener('click', fitToScreen);
        overlay.querySelector('#zoom-100').addEventListener('click', function () { setScaleAt(1, viewCenter()); });
        overlay.querySelector('#zoom-close').addEventListener('click', close);

        stage.addEventListener('pointerdown', onPointerDown);
        stage.addEventListener('pointermove', onPointerMove);
        stage.addEventListener('pointerup', onPointerUp);
        stage.addEventListener('pointercancel', onPointerUp);
        stage.addEventListener('wheel', onWheel, { passive: false });
        stage.addEventListener('dblclick', onDoubleClick);
        window.addEventListener('resize', function () { if (isOpen) { var wasFit = Math.abs(scale - fitScale) < 0.001; computeFit(); if (wasFit) { fitToScreen(); } else { clampPan(); apply(); } } });
        document.addEventListener('keydown', onKeyDown);
    }

    function viewCenter() { return { x: stage.clientWidth / 2, y: stage.clientHeight / 2 }; }

    function computeFit() {
        var vw = stage.clientWidth, vh = stage.clientHeight;
        // Leave a small margin; never enlarge a small image more than 2x
        fitScale = Math.min((vw * 0.96) / natW, (vh * 0.9) / natH, 2);
    }

    function minScale() { return Math.min(fitScale, 1) * 0.5; }

    function apply() {
        img.style.transform = 'translate(' + tx + 'px,' + ty + 'px) scale(' + scale + ')';
        levelLabel.textContent = Math.round(scale * 100) + '%';
    }

    // Keep at least VISIBLE_MARGIN pixels of the image inside the viewport (or the image centered when smaller than the viewport)
    function clampPan() {
        var vw = stage.clientWidth, vh = stage.clientHeight;
        var w = natW * scale, h = natH * scale;
        if (w <= vw) { tx = (vw - w) / 2; } else { tx = Math.min(tx, VISIBLE_MARGIN); tx = Math.max(tx, vw - w - VISIBLE_MARGIN); }
        if (h <= vh) { ty = (vh - h) / 2; } else { ty = Math.min(ty, VISIBLE_MARGIN); ty = Math.max(ty, vh - h - VISIBLE_MARGIN); }
    }

    function fitToScreen() {
        computeFit();
        scale = fitScale;
        tx = 0; ty = 0;
        clampPan();
        apply();
    }

    // Zoom to newScale keeping the image point under (pt.x, pt.y) fixed on screen
    function setScaleAt(newScale, pt) {
        newScale = Math.max(minScale(), Math.min(MAX_SCALE, newScale));
        var ix = (pt.x - tx) / scale, iy = (pt.y - ty) / scale;
        scale = newScale;
        tx = pt.x - ix * scale;
        ty = pt.y - iy * scale;
        clampPan();
        apply();
    }

    function zoomBy(factor, pt) { setScaleAt(scale * factor, pt); }

    function stagePoint(e) {
        var r = stage.getBoundingClientRect();
        return { x: e.clientX - r.left, y: e.clientY - r.top };
    }

    function onWheel(e) {
        e.preventDefault();
        var factor = Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015));
        zoomBy(factor, stagePoint(e));
    }

    function onDoubleClick(e) {
        var pt = stagePoint(e);
        if (Math.abs(scale - 1) < 0.01) { fitToScreen(); } else { setScaleAt(1, pt); }
    }

    function pointerCount() { return Object.keys(pointers).length; }

    function onPointerDown(e) {
        pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
        try { stage.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
        dragMoved = false;
        if (pointerCount() === 1) { stage.classList.add('dragging'); }
        if (pointerCount() === 2) {
            var ids = Object.keys(pointers);
            pinchStartDist = dist(pointers[ids[0]], pointers[ids[1]]);
            pinchStartScale = scale;
        }
    }

    function dist(a, b) { return Math.sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y)); }

    function onPointerMove(e) {
        var p = pointers[e.pointerId];
        if (!p) { return; }
        if (pointerCount() === 1) {
            var dx = e.clientX - p.x, dy = e.clientY - p.y;
            if (Math.abs(dx) + Math.abs(dy) > 0) { dragMoved = dragMoved || (Math.abs(dx) + Math.abs(dy) > 2); }
            tx += dx; ty += dy;
            p.x = e.clientX; p.y = e.clientY;
            clampPan();
            apply();
        } else if (pointerCount() === 2) {
            p.x = e.clientX; p.y = e.clientY;
            var ids = Object.keys(pointers);
            var a = pointers[ids[0]], b = pointers[ids[1]];
            var r = stage.getBoundingClientRect();
            var mid = { x: (a.x + b.x) / 2 - r.left, y: (a.y + b.y) / 2 - r.top };
            dragMoved = true;
            if (pinchStartDist > 0) { setScaleAt(pinchStartScale * (dist(a, b) / pinchStartDist), mid); }
        }
    }

    function onPointerUp(e) {
        var wasSingle = pointerCount() === 1;
        delete pointers[e.pointerId];
        try { stage.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
        if (pointerCount() === 0) { stage.classList.remove('dragging'); }
        if (pointerCount() === 1) {
            // Continue panning with the remaining finger without a jump
            var id = Object.keys(pointers)[0];
            pointers[id] = { x: pointers[id].x, y: pointers[id].y };
        }
        // A plain click (no drag) on the dark background (outside the image) closes the viewer
        if (wasSingle && e.type === 'pointerup' && !dragMoved && e.target === stage) { close(); }
    }

    function onKeyDown(e) {
        if (!isOpen) { return; }
        var step = 60;
        switch (e.key) {
            case 'Escape': close(); break;
            case '+': case '=': zoomBy(1.25, viewCenter()); break;
            case '-': case '_': zoomBy(0.8, viewCenter()); break;
            case '0': fitToScreen(); break;
            case '1': setScaleAt(1, viewCenter()); break;
            case 'ArrowLeft': tx += step; clampPan(); apply(); break;
            case 'ArrowRight': tx -= step; clampPan(); apply(); break;
            case 'ArrowUp': ty += step; clampPan(); apply(); break;
            case 'ArrowDown': ty -= step; clampPan(); apply(); break;
            default: return;
        }
        e.preventDefault();
    }

    function open(sourceImg) {
        if (!overlay) { build(); }
        pointers = {};
        isOpen = true;
        overlay.classList.add('open');
        document.body.style.overflow = 'hidden';
        img.style.visibility = 'hidden';
        img.alt = sourceImg.alt || '';
        var show = function () {
            natW = img.naturalWidth || sourceImg.naturalWidth || 1;
            natH = img.naturalHeight || sourceImg.naturalHeight || 1;
            img.style.width = natW + 'px';
            img.style.height = natH + 'px';
            fitToScreen();
            img.style.visibility = 'visible';
        };
        img.onload = show;
        img.src = sourceImg.currentSrc || sourceImg.src;
        if (img.complete && img.naturalWidth) { show(); }
        hint.style.opacity = '1';
        clearTimeout(hintTimer);
        hintTimer = setTimeout(function () { hint.style.opacity = '0'; }, 4000);
        overlay.querySelector('#zoom-close').focus();
    }

    function close() {
        if (!isOpen) { return; }
        isOpen = false;
        overlay.classList.remove('open');
        document.body.style.overflow = '';
        img.onload = null;
        img.removeAttribute('src');
        pointers = {};
        stage.classList.remove('dragging');
    }

    // Capture phase: take over the click before the <label> toggles the CSS-only checkbox fallback
    document.addEventListener('click', function (e) {
        var target = e.target;
        if (!(target instanceof Element)) { return; }
        var clicked = target.closest('.click-zoom img');
        if (!clicked) { return; }
        e.preventDefault();
        e.stopPropagation();
        open(clicked);
    }, true);
})();
