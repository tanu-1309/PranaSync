# Accessibility checklist

Two parts. Part 1 is checked by the automated browser tests on every run. Part 2 needs a person with the tools named; **it is not done until someone fills in the results column.** Aim: WCAG 2.2 level AA for the pages a patient uses.

## Part 1: checked by the tests (`tests/test_e2e.py`)

| Check | How it is tested |
|---|---|
| Signing in works with the keyboard alone, nothing traps focus, and the focused control shows an outline | `test_keyboard_only_sign_in_then_focus_moves_to_each_new_page_heading` |
| Focus lands on the page heading after a page change | the same test (checked on the Account page) |
| No sideways scrolling at 200% zoom (640 px wide) on Home, Trends, Outlook, How it works, Account and Upload | `test_zoom_200_percent_has_no_sideways_scrolling_on_the_main_pages` |
| No sideways scrolling on a phone (390 px); the review table becomes cards and the original sits beside the values on a wide screen | `test_the_page_works_on_a_phone_sized_screen`, `test_the_review_page_shows_the_original_beside_the_values_and_stacks_into_cards_on_a_phone` |
| Review-page controls have labels and units; table headers are real headers (`scope`) | built that way in `web/js/review.js`; **not** asserted by a test |
| Sign-up, recovery and delete flows by keyboard | **not tested**: only sign-in is; do it in Part 2, item 2 |
| Contrast, screen-reader output, forced colours | **not tested**: see Part 2 |

## Part 2: by a person (fill in the Result column)

Use each tool on **Sign in, Home, Upload and review, Analytics and outlook, Account**.

| # | Tool and what to do | Pass means | Result (pass / fail / note) | Who, date |
|---|---|---|---|---|
| 1 | **Screen reader**: NVDA (free) with Edge or Firefox, or VoiceOver on a Mac or iPhone. Sign in, read Home, upload a document, correct a value. Do not look at the screen | Every control is announced with a sensible name; the ring says "24 of 28 measures within their usual range"; the review table is read cell by cell with its headings; errors are announced | | |
| 2 | **Keyboard only** (unplug the mouse): Tab, Shift+Tab, Enter, Space, Esc | Every action is reachable, focus is always visible, no keyboard trap, the menu closes with Esc | | |
| 3 | **Zoom 200% and 400%** in the browser | No text is cut off, no horizontal scrolling, nothing overlaps | | |
| 4 | **Text size only** (browser setting "larger text") | Layout still works | | |
| 5 | **Windows High Contrast / forced colours** | Buttons, focus and the ring are still visible | | |
| 6 | **Dark mode** (if the system is set to dark) | Text is readable, charts are readable | | |
| 7 | **Phone**: a real phone, portrait and landscape | Review table is cards, buttons are easy to hit (at least 44 px), nothing is cut off | | |
| 8 | **Browsers**: Edge, Chrome, Firefox, Safari | Sign in, upload, review, Home all work the same | | |
| 9 | **Colour alone**: print Home in greyscale | Every "outside the range" is also said in words | | |
| 10 | **Reduced motion** (system setting) | The ring and background do not animate | | |

## Free tools

NVDA (nvaccess.org), the browser's built-in accessibility panel, and Lighthouse in Chrome DevTools for a first automated look. A passing Lighthouse score does not replace items 1 and 2.

## Record the issues

Put each failure in `docs/ACCESSIBILITY_RESULTS.md` with the page, the tool, what happened and the fix, and add a browser test for each one fixed.
