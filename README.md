# FontFetch

Show it a picture of text and it tells you which fonts look closest. If a font isn't installed on your
computer, one click downloads it (when it's a free font) and a simple guide shows you how to install it on Windows.

---

## 1. What you need
- A Windows PC.
- Any Python is fine. If you have Python 3.10 to 3.14 it is used. If you only have a newer one (such as 3.15, which some
  libraries do not support yet), `install_and_run.bat` downloads a private copy of Python 3.12 by itself
  (about 30 MB, no admin rights, your own Python is untouched).
- Internet for the first setup, and for downloading fonts and previews later.

## Dark mode

Open **View > Theme** and choose *Same as Windows* (default), *Light* or *Dark*. FontFetch remembers your choice and, with *Same as Windows*, switches by itself when Windows changes between light and dark.

## 2. Start it
1. Unzip the FontFetch folder anywhere.
2. Double-click **`install_and_run.bat`**. The first time it sets itself up (a few minutes), then opens the app.
3. Next time, just double-click **`run_fontfetch.bat`**.

**Setup failed?** Check your internet connection and run it again. `find_python.bat` shows which Python versions you have.

**Want a normal program (FontFetch.exe)?** After step 2, double-click `build_exe.bat`. The program appears in the `dist\FontFetch` folder.

## 3. Use it
1. Get a picture into the app: **Open picture**, **Paste picture** (take a screenshot with Win+Shift+S first), or drag a file onto the window.
2. Drag a box around just the text you want to identify. (Double-click to clear the box.)
3. Press **Find the font**. The first start takes a minute because it reads the fonts already on your computer.
4. Read the results, best match first. Each one shows your preview text in that font, and a badge:
   - **Green** (installed): already on your computer, including Windows' own fonts. Nothing to do.
   - **Orange** (not installed, free to download): press **Download font**.
5. You can type your own words in the **Preview text** box to see how each font looks with them.

<img width="1919" height="1047" alt="ff" src="https://github.com/user-attachments/assets/28ab4c3d-191f-4e77-8f9f-672ebfc72098" />

## 4. Downloading and installing a font
Press **Download font** on an orange result. The font is saved in `Downloads\FontFetch\<font name>` and a guide opens.

The short version of installing it:
1. Open the folder (the guide has an **Open folder** button).
2. Right-click the `.ttf` or `.otf` file and choose **Install**.
   (Windows 11: choose **Show more options** first, then **Install**.)
   Or double-click the file and press the **Install** button at the top of the window.
3. Close and reopen the program you want to use the font in (Word, Photoshop, etc.).

Other ways and troubleshooting are in the app under **Help > How to install a font on Windows**.
If a font has several files (Regular, Bold, ...), install them all.
Use **File > Download folder** to change where fonts are saved.

## 5. Tips for better results
- Sharp, large, straight-on text works best. Avoid photos taken at an angle.
- Include text with several different letters (a word or two is better than "ii").
- Crop to just the text so the background isn't read as letters.
- If text is light on a dark background and the result looks wrong, set **Text colour** in the left panel.
- Look at the whole list, not just the first result. The right font is often in the top ten.
- The small picture above the results shows the letters the app read, in boxes. If the boxes are on the wrong things, crop tighter or try a bigger picture.

## 6. What it can and can't do
- It searches the fonts on your computer plus about 2,000 free Google Fonts. Paid fonts (Helvetica, Gotham, ...) can't be downloaded; you'll see the closest free lookalikes instead.
- Joined-up script and handwriting fonts are hard and often give rough guesses.
- Accuracy was tested only on computer-made images, not real photos. On clean text the right font was first about 78% of the time and in the top ten about 92%. On a harsh imitation of phone photos (uneven light, blur, small text, camera at an angle) it was first about 31% and in the top ten about 50%.
- Your pictures never leave your computer. The internet is used only to download fonts and to preview fonts you haven't downloaded.
- Free fonts have their own licences (usually the SIL Open Font Licence). A licence file is saved next to each download when available.

## 7. Problems
| Problem | Try this |
|---|---|
| Setup says no Python was found at all | Install Python 3.12 from python.org and tick "Add python.exe to PATH" |
| Setup fails downloading | Check your internet connection or firewall and run it again |
| "Fewer than 3 clear letters" | Use a bigger, sharper picture or drag a box around the text |
| Previews or downloads fail | Check your internet connection or firewall |
| Font installed but not in your program | Close and reopen the program (restart the PC if needed) |

## For developers
- `python run.py` starts the app. `python run.py identify picture.png` prints matches without a window.
- `python tests/test_fontfetch.py` runs the tests.
- `fontfetch/data` holds the font list and the letter-shape data. Rebuild with `tools/build_catalog.py` and `tools/build_bank.py`.
- Code is MIT licensed. See `LICENSE`.
