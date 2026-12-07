"""The plain-English steps for installing a font on Windows."""

TITLE = "How to install a font on Windows"

STEPS = [
    ("Open the folder with the font",
     "Click “Open folder” below. You will see one or more font files ending in .ttf (or .otf). Ignore the other files."),
    ("Install it (easiest way)",
     "Right-click the font file and choose “Install”. On Windows 11, if you do not see “Install”, click “Show more options” first.\n"
     "To make the font available to every user on this PC, choose “Install for all users” instead (Windows asks for permission)."),
    ("Or: double-click it",
     "Double-click the font file. A preview window opens. Click the “Install” button at the top left."),
    ("Or: drag it into Settings",
     "Open Settings > Personalization > Fonts. Drag the font file into the box that says “Drag and drop to install”."),
    ("Start using it",
     "Close and reopen programs such as Word, Photoshop or Canva if they were already open. Then pick the font by name in the font list. "
     "Some fonts come in several styles (Regular, Bold, Italic). Install all the files if you want all the styles."),
    ("If something goes wrong",
     "If Windows says the file is not a valid font, download it again. If “Install” is greyed out, copy the file somewhere else (such as your "
     "Documents folder) and try again from there."),
]


def as_text():
    return "\n\n".join(f"{i}. {t}\n{b}" for i, (t, b) in enumerate(STEPS, 1))
