# Accessibility test notes

## Verified workflows

| Workflow | Verification |
| --- | --- |
| Keyboard entry | Tab reaches both skip links. Enter opens the process outline and moves focus into it. |
| Search and traversal | The browser test uses slash to reach search, Enter to select a result, Right Arrow to follow a connection, and the keyboard to answer a review question and undo the correction. |
| Decisions and loops | A browser accessibility-tree snapshot checks branch names, links, uncertainty, and return destinations. The keyboard test also opens the editor for a confirmed connection. |
| Direct editing | A browser test places and moves a step on the original image, edits its label, and connects it to another step. It opens the arrow editor with Enter and reverses the direction. Placement and connection modes also offer **Use form** for keyboard entry. |
| Guest work and sharing | An unseen image goes through actual OCR. The browser test edits a step, saves it, and opens the corrected graph via its guest URL. |
| Export | The offline HTML test searches for a step, follows a corrected branch link, moves focus to its heading, and reads the next step in reading order. |
| Automated accessibility | axe-core runs against the mobile outline in both themes and against the standalone HTML after loading it offline. |
| Reduced motion | Browser workflows run with reduced motion enabled. Route highlights still appear and route updates have text equivalents. |
| Notes and dense diagrams | Notes can be reviewed and edited via named controls. A browser test checks that the note survives export. A wide upload test checks keyboard search, automatic step magnification, and horizontal scrolling in the source viewer. |
| Fullscreen and resizing | Both reconstruction themes include the graph and its controls. Browser checks cover fullscreen, keyboard dismissal in its fallback mode, and retained canvas focus when resizing or switching views. |
| Uploaded routes | Browser tests trace an upload whose steps have no explicit Start or End. A second uploaded route stops at an unconfirmed arrow, then completes after correction. |
| Mobile layout | A 390-pixel viewport shows the semantic outline without horizontal page overflow. |

## Screen-reader walkthrough

Use VoiceOver with Safari or NVDA with Firefox or Chrome. Start at the workspace skip links, open the process outline, and navigate its headings and list. On **Support ticket triage**, confirm the decision has named Yes and No choices and that the initial No suggestion says it needs review. Follow the Yes choice and verify the destination heading receives focus. In **Diagram**, reach **Add step** with Tab and choose **Use form**. Check the labels for step text and type, then cancel and verify focus returns to the workspace. In **Payment and retry**, verify that the retry step identifies the step it returns to. Repeat the heading, search, and branch checks on the standalone export with the network disconnected.

The browser tests exercise the semantic structure, named controls, announcement regions, and focus sequence that support this walkthrough. A native screen-reader session and usability sessions with recruited participants are still pending. Automated accessibility results apply to the tested states.
