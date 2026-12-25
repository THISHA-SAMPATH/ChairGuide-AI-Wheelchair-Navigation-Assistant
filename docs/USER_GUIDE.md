# ChairGuide user guide

ChairGuide is a simulator of a power wheelchair with a driving copilot. You can watch it drive, drive it yourself, and check whether a wheelchair fits in your home.

**It is a simulation.** It does not control a real wheelchair, is not a medical device, and has not been tested with wheelchair users.

## Install and start

You need [Python 3.12 or newer](https://www.python.org/downloads/). On Windows, tick **Add python.exe to PATH** while installing it.

1. Get ChairGuide:
   - **Release zip**, if the project's GitHub page offers one: download it and unpack it. The web app is already built.
   - **Source code:** you also need [Node.js 22 or newer](https://nodejs.org) to build the web app.
2. Start it:
   - **Windows:** double-click `start.bat`. If Windows warns about an unknown publisher, that is because the file is not signed.
   - **macOS or Linux:** run `./start.sh` in a terminal.
3. The first start downloads what it needs and takes a few minutes. After that it takes seconds. Your browser opens by itself.

Keep the window open while you use ChairGuide. To stop, press Ctrl+C in it or close it. To remove everything, delete the folder.

## Watch it drive

Open **Watch**. Choose a world, a wheelchair, and who drives: the simulated driver with the copilot, with the earlier controller, alone, or a fixed route. Press **Drive this world**. This can take a minute on a slow computer. Then use the bar under the picture to move through the drive.

Under **Fault** you can break something after 3 seconds, such as the LiDAR or a motor, and see what the chair does.

## Drive it yourself

Open **Drive** and press **Start driving**.

| | Keyboard | Gamepad | On screen |
|---|---|---|---|
| Drive | Arrow keys or W A S D | Left stick | Arrow buttons |
| Stop until you press Resume | X | B or ○ | Stop |
| Take over from the copilot | Hold O | Hold A or ✕ | Hold to take over |

- **Let go and the chair stops.** The copilot never moves the chair on its own.
- **If you can't hold a button down,** tick *I can't hold buttons*. Then one press starts and the next one stops.
- **Choose a destination:** press the button, then click the floor or use the four arrows that appear.
- **Tell the chair how to drive:** type or say, for example, "slow down" or "give me more room". This changes settings only. Voice is not an emergency stop.

What the chair may tell you:

| Message | Meaning |
|---|---|
| waiting for a person | It stopped until the person has passed. |
| please back up | It found no safe way forward. Look behind you and back up a little. The scanners at the back miss low and high things. |
| sensor fault | The LiDAR readings are bad or too old, so it stopped. |
| drive fault | The chair is not moving as told, so the brakes are on. Let go for a second to try again. |

## Check your home

Open **Check a home**.

1. Draw your rooms, doors and furniture with their real measurements, or load the example flat.
2. Choose a wheelchair size, or type your own.
3. Read the report. It shows which places the chair can reach, which doors are too narrow, and which changes would open up more of the home.
4. Save the plan to a file, print the report, or drive the plan in 3D.

Without a mouse, use the **Things in the plan** panel: add walls, doors, furniture and places there, choose any item from the **Edit** list, and type its position. With the plan itself focused, the arrow keys move the chosen item and Delete removes it.

The report only compares the measurements you typed. Ask an occupational therapist before you rely on it, and a builder before you change a wall.

## See the results

Open **Results** for the saved tests: how often the chair arrived or hit something, with and without the copilot, and what happened when parts broke. All of it comes from simulation.

The first 2D prototype, with its voice settings, caregiver summary and door-width standards, is under **More tools → Doorway lab** at the bottom of the start page. The physics check is there too.

## Accessibility

- Everything can be done with the keyboard, except turning the 3D view, which only changes the camera.
- `npm run a11y` checks every screen in Chrome with axe-core against WCAG 2.2 A and AA rules, at desktop and phone size, and checks that nothing is too wide for a 320-pixel screen. It currently finds no problems.
- Automatic checks find only part of all problems. ChairGuide has not been tested with disabled people or with screen readers. If something does not work for you, please open an issue on GitHub.

## Privacy

ChairGuide runs on your computer and accepts connections only from it. Your home plan and driving are not sent anywhere. These parts do use the internet:

- **Speech** may be sent to your browser's maker to turn it into text.
- **Voice requests and incident reports** go to Nebius, and standards searches to Tavily, but only if you put your own keys in a file called `.env`. Without keys, built-in answers are used.

## If something goes wrong

| Problem | What to do |
|---|---|
| "needs Python 3.12 or newer" | Install it, then start again. |
| "Another program is using port 8000" | Close that program, or run `python launch.py --port 8001`. |
| "The web app has to be built once" | Install Node.js, or use a release zip. |
| "The 3D physics could not be installed" | The rest still works. Starting again tries once more. |
| The simulation runs slower than real time | Close other programs and plug in the laptop. |
| Something else is broken after an update | Delete the `.venv` folder and `web/node_modules`, then start again. |
