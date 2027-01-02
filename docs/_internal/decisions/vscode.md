# VS Code

**Y318 – The extension is checked by a program on Windows, macOS and Linux, and tried once by hand on
Windows.** The checks run on GitHub in the real desktop program: create a project, install, run, and stop
with the cleanup. By hand: the buttons and the debugger. Until both are done, the extension's page says
that it was tried on Linux only. *Why:* Stop works differently on Windows. If it doesn't reach the test,
the cleanup doesn't run and a supply can stay on. A try by hand alone has to be repeated for each release.
macOS has only the check by a program. *Not built yet: #221.*

**Y452 – Create Project offers Blank first, and every starter asks which AI assistant to set up (2027-01-02).** Blank
is TesterKit and the project's files without an example test, before Bringup, Bench and Factory. The list of assistants
comes whether or not one is found or signed in, and None is an answer. *Why:* Blank is the one to use with an assistant,
and an editor where nobody had signed in to Copilot yet made a project without its skills and didn't say so.
