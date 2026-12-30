## Prototypes

A prototype is a small set of static pages that shows how something could look or feel. You publish it with `factory preview publish`, and the owner opens it from the ticket. It ships nothing.

- **Make one when trying it settles more than reading or a picture would:** a flow, a layout, how something feels to use. When a picture is enough, a picture is cheaper: attach it instead.
- **What it is:** a short flow of two to five screens the owner can click through, with sample data and nothing behind it, sized for a phone unless the thing is made for a larger screen.
- **For the gallery**, include a short plain-text description of the flow in `description.txt` (up to 500 characters). If you can capture a representative screen using sample data, save it as `thumbnail.png` beside `index.html`. The owner can review that picture before posting it to the issue.
- **Several screens: keep them in the browser's history, and include the script.** The owner can open a prototype full screen, and its Back button works only if the page includes `<script src="/previews/factory.js"></script>` and the screens live in the browser's history. Move between screens by changing the address's `#hash` (links like `<a href="#detail">`, then show the screen the hash names, on load and on `hashchange`) or with `history.pushState`. Never swap screens by showing and hiding them with nothing in the history: Back would then leave the prototype instead of going to the screen before. A prototype of one screen needs neither.
- **Local files only.** No address of any kind: no web fonts, no scripts or images from the web, no network calls. The pages are served shut in a sandbox, where none of those load. Copy what you need (a stylesheet, a palette) into the folder.
- **Nothing private in sample data:** no real names, emails, tokens or customer data, and nothing taken from anything live. Make it up.
- **To compare options, make one prototype** with the options as a setting the owner flips. Make one for each option only when the directions differ so much that one page cannot hold both.
- The next question or idea round in this turn refers to the last prototype you published. To refer to another revision on the same ticket, use `factory ask --preview ID` or set `preview_id` in the round JSON. Use the ID printed by `factory preview publish`. Never paste a private preview address into the question.
- **Say what to try,** in one line, and which settings to flip. Your words must still work for someone who never opens it.
- **Never change what the owner has seen.** After feedback, copy the folder, change the copy and publish that. The earlier revisions stay as they were seen.
- **When shipping**, check `factory evidence list --review` for the owner’s explicit agreement and adjustments. A selection or reply alone does not record agreement. Keep prototype access and feedback private.
- **Keep the folder out of your commits.** A prototype is never part of a change.

{adjustments}
