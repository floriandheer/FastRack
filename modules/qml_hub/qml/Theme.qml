pragma Singleton
import QtQuick

// The colours of dark and light mode. The ones that come from Python (the categories, the windows drawn by tkqt.py) are made
// for dark mode: surface(), ink(), tint() and over() say what they are in light mode, and leave them alone in dark mode.
QtObject {
    property bool light: false          // Main.qml and Tool.qml set these, Main.qml also compact
    property bool mac: false
    property bool compact: false        // little room beside a page's title, the same on every page: Places.qml has only icons
    readonly property string mono: mac ? "Menlo" : "Consolas"
    readonly property int gap: 8        // around the islands at both sides (the folding panels), and how round they are
    readonly property int round: 10
    // For the flags of every window but the hub's. While FastRack is fullscreen, a Mac gives a window that can be fullscreen
    // too a desktop of its own, even a small one; with this it comes in front of FastRack.
    readonly property int inFront: mac ? Qt.CustomizeWindowHint : 0

    readonly property color bg: light ? "#ebeff4" : "#0d1117"
    readonly property color raised: light ? "#ffffff" : "#161b22"
    readonly property color card: light ? "#ffffff" : "#1c2128"
    readonly property color field: light ? "#ffffff" : "#0d1117"
    readonly property color button: light ? "#dce2e9" : "#262c36"
    readonly property color hover: light ? "#e2e8ee" : "#262c36"
    readonly property color line: light ? "#c8d0d9" : "#30363d"
    readonly property color fg: light ? "#1f2328" : "#f0f6fc"
    readonly property color strong: light ? "#000000" : "#ffffff"
    readonly property color muted: light ? "#505963" : "#a5b1c2"
    readonly property color dim: light ? "#5f6872" : "#8b949e"
    readonly property color faint: light ? "#69727d" : "#7d8896"
    readonly property color off: light ? "#87909b" : "#6e7681"
    readonly property color accent: light ? "#0969da" : "#58a6ff"
    readonly property color picked: light ? "#cfe3fc" : "#1c314b"
    readonly property color primary: "#1f6feb"
    readonly property color green: light ? "#1f883d" : "#20743b"
    readonly property color good: light ? "#1a7f37" : "#3fb950"
    readonly property color star: light ? "#b07600" : "#e3b341"
    readonly property color error: light ? "#cf222e" : "#f85149"
    readonly property color warning: light ? "#8f5f00" : "#d29922"
    readonly property color onColor: "#ffffff"          // on a category's colour, or on primary
    readonly property color knob: light ? muted : "#c9d1d9"
    readonly property color close: "#8e2a2a"
    readonly property color paper: "#fbfaf5"            // of a receipt, in both modes
    readonly property color paperInk: "#1b1b1b"
    readonly property color paperFaint: "#8a8a8a"
    readonly property color none: "#000000"             // of a card without a project, which doesn't show
    readonly property var plain: ["#0d1117", "#161b22"]     // backgrounds from Python on which a button gets a button's colour
    readonly property color shade: light ? "#60000000" : "#a0000000"        // over the hub, behind a question

    // A text of the app, with the keys as a Mac's keyboard has them.
    function keys(text: string): string {
        return !mac ? text : text.replace(/Ctrl\+/g, "\u2318").replace(/Ctrl-/g, "\u2318-").replace(/Alt\+/g, "\u2325").replace(/Shift\+/g, "\u21e7")
                                 .replace(/Backspace/g, "\u232b").replace(/in Explorer/g, "in Finder")
                                 .replace(/\(F5\)/g, "(\u2318R)").replace(/press F5\b/g, "press \u2318R")
    }

    // Text on a button or tile of this colour.
    function on(fill: color): color { return light && fill.a > 0.5 && contrast(fill, "#ffffff") > 2 ? "#ffffff" : fg }
    // A button under the mouse.
    function lit(fill: color): color { return light ? Qt.darker(fill, 1.08) : Qt.lighter(fill, 1.25) }
    // A button in a category's colour, for text in fg.
    function soft(c: color): color { return light ? Qt.tint(raised, Qt.alpha(c, 0.25)) : Qt.darker(c, 1.5) }

    // ----- dark mode's colours, in light mode

    // A background: the dark greys get the grey with the same part in light mode. Real colours stay.
    function surface(c: color): color {
        const top = Math.max(c.r, c.g, c.b)
        if (!light || c.a === 0 || top > 0.42 || top - Math.min(c.r, c.g, c.b) > 0.12) return c
        return top < 0.085 ? "#e0e6ed" : top < 0.11 ? bg : top < 0.145 ? raised : top < 0.165 ? "#f4f6f9" : top < 0.19 ? "#d5dce4" : top < 0.22 ? hover : line
    }
    // Text: as readable as it was. Greys keep their order; colours only get dark enough to read.
    function ink(c: color): color { return light ? readable(c, 4.5) : c }
    // An icon can stay brighter than text.
    function tint(c: color): color { return light ? readable(c, 3) : c }
    // Text on a background that also came from Python.
    function over(fill: color, c: color): color { return fill.a > 0 && Qt.colorEqual(surface(fill), fill) ? c : ink(c) }

    property var _known: ({})
    function readable(c: color, least: real): color {
        const key = c + "/" + least
        if (_known[key] === undefined) {
            const grey = Math.max(c.r, c.g, c.b) - Math.min(c.r, c.g, c.b) < 0.13
            const want = grey ? Math.min(14, contrast(c, "#0d1117")) : least
            let l = c.hslLightness, out = Qt.rgba(c.r, c.g, c.b, c.a)       // a copy: c changes and goes with the label it came from
            while (contrast(out, bg) < want && l > 0) { l -= 0.01; out = Qt.hsla(Math.max(0, c.hslHue), c.hslSaturation, Math.max(0, l), c.a) }
            _known[key] = out
        }
        return _known[key]
    }
    function contrast(a: color, b: color): real {
        const part = v => v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)
        const bright = c => 0.2126 * part(c.r) + 0.7152 * part(c.g) + 0.0722 * part(c.b) + 0.05
        const x = bright(a), y = bright(b)
        return Math.max(x, y) / Math.min(x, y)
    }
}
