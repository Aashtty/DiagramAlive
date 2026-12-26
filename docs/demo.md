# Two-minute DiagramAlive demo

Open the [Support ticket triage sample](https://diagramalive.vercel.app/?sample=support-ticket-triage). It has seven steps and a faint **No** arrow, which gives you a concrete correction to show.

| Time | On screen | What to explain |
| --- | --- | --- |
| 0:00–0:20 | Select **Is it urgent?** and point to the same decision in the original. | DiagramAlive turns the image into a graph of named steps and directed connections. The source stays visible for comparison. |
| 0:20–0:45 | Open **1 item to review** and choose **Add to standard queue** for the faint arrow. | A tentative connection stays open for review until someone checks the source. Confirming it makes that branch available for tracing. |
| 0:45–1:05 | Select **Receive support ticket**, choose **Edit step**, and rename it to **Log support ticket**. | The editor shows the original crop. A step can also be moved or connected directly from the canvas. |
| 1:05–1:30 | Switch to **Outline**. Press **/**, type **urgent**, then press Enter. Follow a branch with the keyboard or open **View paths** to trace it visually. | The diagram and outline use the same edited graph. The outline gives a text route through the branches. |
| 1:30–2:00 | Clear search and choose **Review workspace**, then **Mark reviewed** and confirm. Export **Accessible HTML**. Open the file, find **Is it urgent?** in the outline, and follow its **No** branch. | The exported file carries its own diagram, outline, search, and navigation and opens offline. |

To demo image recognition itself, upload the [equipment inspection fixture](../tests/fixtures/equipment-inspection.png). It should reconstruct **Start**, **Inspect equipment**, **Record inspection**, and **End**, with three directed connections. The built-in sample starts with a preloaded graph.

[Arrow review screenshot](screenshots/review.png) · [Step editor screenshot](screenshots/edit-step.png) · [Recognition evaluation](evaluation.md)
