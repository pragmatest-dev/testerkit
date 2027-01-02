# Operator guide

Test one unit from the browser, from the start to the result, and go on to the next. You need the address of the operator screens and the names to pick for **Part** and **Profile**. The person who set up the test knows them.

**At a real bench, Start Test controls the real instruments and the unit.** Make sure that the bench is ready before you press it, and that you know [how to stop the test](#stop).

## Start

1. Open the address and choose **Launch Test** at the left.
2. Pick the **Part**, the product you're testing. If there is only one, it is already picked.
3. Type or scan the serial number into **UUT Serial Number**. UUT means the unit under test. If the form shows one field per site, scan each unit's number into the field with its site's name.
4. Pick the **Profile** you were given. A profile is a named setup of the test. If you leave it empty, the project's default profile is used, which may have other limits.
5. Look at **Mock instruments**. If it is checked, the instruments are replaced by [mocks](../stations/mocks.md), objects that return preset values, and **your unit isn't tested**. For a real unit it has to be unchecked.
6. Leave **Run as** on **The profile's phase**, and **Station** as it is, unless you were told to change them. Fill in the other fields you were told to.
7. Press **Start Test**.

The [run page](run-page.md) opens and shows the step the test is at and the readings as they come in.

## Questions

When the test needs you, it waits and shows a question:

![A question with the text "Seat the board in the fixture and close the lid." and the buttons Stop run and Confirm](../_assets/operator-ui/operator-guide.png)

- For an instruction, do what it says, then press **Confirm**.
- For a question, pick or type the answer, then press **OK**.

If you closed the question by accident, press **Answer** on the amber line. If you left the screen, click the bell at the top right, then **Go →** beside your unit.

## Stop

**If something is at risk, use the emergency stop or switch the outputs off at the instruments first.** TesterKit is not a safety device.

- **When a question is open,** press **Stop run**, and **Stop run** again when it asks. It stops the whole test. If several units are tested at once, it stops only the unit that asked. **Keep testing** goes back to the question.
- **When no question is open,** no button stops the test, and closing the browser doesn't either. Press Ctrl+C once in the terminal where `testerkit serve` runs, and wait until it ends. This stops all tests started from the screens. Start `testerkit serve` again before the next test.

Both ways run the cleanup that belongs to the test. **An output stays on if that cleanup doesn't switch it off,** so look at the instruments before you touch the unit. [Stop a run](../runs/stop-a-run.md) has the details.

## Result

At the end, the word beside **Launch:** changes from **RUNNING** to the result:

| Result | Meaning |
|---|---|
| **PASSED** | Every check was in its limits. |
| **FAILED** | At least one check was out of its limits. |
| **ERRORED** | Something went wrong in the test itself. |
| **TERMINATED** | The test was stopped, for example with **Stop run**. |
| **ABORTED** | The test was cut off, and an output can still be on. |

After the last three, you don't know if the unit is good. Ask the person who set up the test before you test it again.

Press **View Full Results →** and open the **Measurements** tab to see each value beside its limits.

## Next unit

Choose **Launch Test** again, and enter the next serial number. The form starts fresh each time, so check **Profile** again.

## Problems

- **The page says "The launch ended before any site's run started."** The test never started. The card gives the reason. If not, read the output below it: it is near the end, on a line with `ERROR`.
- **You entered the wrong serial number.** [Stop](#stop) the test and start again. The stopped run stays in the results.
- **You closed the browser.** The test goes on. Open the address again and click the number of running tests at the top right, such as **1 running**. A click on the test in the list opens its run page.

## Related pages

- [Launch](launch.md): every field of the form, and how to bookmark it.
- [Run page](run-page.md): what the screen shows during a test.
- [Answer a prompt](../runs/answer-a-prompt.md): the other places where a question can be answered.
