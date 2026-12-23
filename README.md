# Check printer

A free script for printing your own checks at home on blank check paper, without buying check printing software. You supply the printer and the paper. It makes a print-ready PDF of numbered blank checks, three to a page: run it, answer a few questions, and print.

This is a DIY project for printing checks on **your own bank account**. It isn't a bank product or certified check software, and it comes with no guarantee that a bank will accept the result. Test on plain paper, then try one small check before you print a stack.

## Setup (once)

1. Install [Python](https://www.python.org/downloads/) 3.10 or newer. On Windows, tick **Add Python to PATH** in the installer.
2. Open a command prompt in this folder and run:
   ```
   python -m pip install -r requirements.txt
   ```
3. Add a MICR font ([see below](#get-a-micr-font)).

## Check paper

Use blank **standard business 3-up** check paper: a letter-size sheet (8.5 x 11 inches) that tears into three checks, each 8.5 x 3.5 inches, with nothing printed on it but the background. "3-up" just means three checks to a sheet.

This was made for paper labeled `FORM# 140-7000 (Standard Business 3-up)`. MySoftware and Avanquest have sold blank business checks as Form 7000. Other brands should work if the check size is the same, so go by the measurements, not the form number.

These won't line up with the template: personal or wallet-size checks, and voucher checks (one check with stubs).

## Get a MICR font

The numbers along the bottom of a check use a special font called MICR E-13B. It isn't included here, so you need to add one.

A free one that works is **GnuMICR**, by Eric Sandeen, released under the GPL:

1. Go to [github.com/alerque/gnumicr](https://github.com/alerque/gnumicr).
2. Click `GnuMICR.ttf`, then the download button.
3. Put the file in this project's `fonts` folder. The script finds it by itself.

You can use a different MICR font if "micr" is in its name and it uses the letters `A`, `B`, `C` for the transit, amount and on-us symbols. Some fonts use other letters, so check the bank line on your test page. Keep only one MICR font in the folder.

Banks' check readers are built for magnetic (MICR) ink or toner. Checks printed with ordinary ink are often read as images instead, but a bank can still reject them or charge a fee.

## Print checks

1. Run:
   ```
   python make_checks.py
   ```
2. Press Enter for regular checks, or type `2` for a [void check](#void-checks).
3. The first time, it asks for everything and remembers it:
   - `KEY_1`: your routing number (9 digits), saved in `keys.py`
   - `KEY_2`: your account number, saved in `keys.py`
   - Name, address, bank and check size, saved in `config.json`
   - Check numbers: `200-299`, just `207`, or a mix like `207, 210-212`

   After that, press Enter to keep your saved details and only the check numbers are left. It suggests the next page of numbers after your last batch.
4. Print the PDF from the `output` folder.

**Getting the size right:** keep the check size at `1` for standard business 3-up paper. Print one page on plain paper and hold it up against your check paper before you use the real thing. If the checks come out too big for your paper, run the script again, type `c`, and enter a smaller check size. Use the same print settings every time, because "Fit to page" shrinks the page slightly and "Actual size" doesn't. "Actual size" keeps the bank line at exactly the standard size.

If the last page isn't full, its unused checks are left blank.

To change your details, type `c` when it shows them, or edit `config.json`. To change the keys, edit `keys.py` and keep the quotes.

## Void checks

Employers and billers often ask for a void check to set up direct deposit or automatic payments. Type `2` at the first question to make one. It has your real name, bank, routing and account numbers, with check number 555 and VOID in big letters across it. It saves as `void.pdf`, with one check at the top of the page, and doesn't change your place in your check numbers. Plain paper is fine.

It shows your real account number, so only give it to someone you trust with that.

## Edit the template

Open `template.psd` in Photopea or Photoshop, change anything you like, and save it as a PSD. The script fills in these text layers on each check, using the position, font, size and color you give them:

- `{name}`, `{address}`, `{city}`, `{bank}`, `{number}`. Keep the text in the braces as it is. You can delete any of them except `{number}`, as long as you delete it from all three checks.
- The bank line: the routing, account and check numbers in that order, with spaces between them. The digits are placeholders. The letters `A`, `B` and `C` print as bank symbols.

If you switch one of those layers to a different font, put its `.ttf` file in the `fonts` folder.

## Keep private

`.gitignore` is a whitelist: git ignores everything except the files listed in it, so `keys.py`, `config.json`, `output/` and your MICR font never get uploaded. If you add a file that should be in the repo, add a `!` line for it.

That doesn't apply if you drag files onto the GitHub website, so leave the private ones out yourself.
