# Accessibility

PDF Reader follows Microsoft's [accessibility guidelines for Windows apps](https://learn.microsoft.com/windows/apps/design/accessibility/accessibility) as far as its toolkit (Tkinter / Tk 9.0) allows.

## What is supported

| Guideline | How PDF Reader meets it |
|---|---|
| **Keyboard access** | Every command is in the menu bar (Alt + underlined letter) and has a shortcut. Tab moves between toolbar controls; the page area takes focus so arrow keys, PgUp/PgDn, Home/End and Space scroll it. Press **F1** for the full list. |
| **Visible focus** | The focused button, page box or page area shows a 2-pixel highlight border. |
| **Screen readers** | The menu bar is a native Windows menu. Toolbar controls carry accessible names ("Open", "Previous", "Page number", "Zoom in", …) and announce focus changes. The window title always says the file name, page number and zoom, and dialogs are standard Windows message boxes. |
| **Reading document text** | **Edit > Copy page text** (Ctrl+C) copies the current page's text so it can be read in Notepad, Word or any app your screen reader handles well. Scanned pages without a text layer get a message saying so. |
| **High contrast** | When a Windows Contrast theme is on, the app's background, text and focus colors switch to the theme's colors, including if you turn it on while the app is open. Document pages are shown as authored, the same as in Microsoft Edge. |
| **Text size** | Settings > Accessibility > Text size enlarges all of the app's text. The menu bar always follows it, and every toolbar command is also in the menus if the toolbar gets too wide. |
| **Display scaling** | The app is DPI-aware and stays sharp at any Windows scale setting. |
| **Color** | Nothing is conveyed by color alone. Interface text meets WCAG AA contrast. |

## Known limitations

- Tk 9.0 exposes toolbar controls to screen readers as named "panes" rather than as buttons, and the page-number box's typed value isn't read back. Full native roles arrive with Tk 9.1, which Python does not ship yet.
- The text inside the page view is a picture. Use **Copy page text** to read it.

Please report accessibility problems at <https://github.com/silverbreez1701/PDFReader/issues>.
