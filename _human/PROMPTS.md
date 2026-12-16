# Prompt scratchpad

> [!CAUTION]
> These are _not_ instructions to a live Claude (or other AI model) session. It is a scratchpad for humans only. Ignore this file.

## UX design

Build an actual pretty UX using the design system in `frontend/`. Access the Presto at will, it's dedicated to you for the duration of this task.

Add a feature whereby three quick taps anywhere on the screen passes the user into an engineering screen otherwise unreachable from the main UX, which is essentially the screen we have now. Raw data from the sensors. When we implement wi-fi and network connectivity it will also have data from that, but that's down the road. Return to the main UX on the next tap. Do not time out of the engineering screen.

The design system should have all you need to know about how it wants things to look. Feel free to ask questions, but do so _early_ so that you can basically be left alone to get on with it.

Questions you previously asked when I tried running this in a cloud session before realising that was a bad idea:

> Where do the three taps go? On Home, every tap already does something. A tap on the left or right third changes page, the verdict card opens Verdicts, and the tiles open History or Light. Five taps would trigger those first. I'd put the gesture on the header strip, the top 60 px with the time and date, which has no action.

The header strip is perfect. Do that. I'm aware we have a half-second touch filter, so the tap pattern will be one tap every half second.

> Four pages instead of five? The design makes the readout page 5 of 5. As a hidden engineering screen it drops out, leaving Home, Verdicts, History and Light, with four dots.

Four. The engineering screen should be reachable through the tap sequence only.

> Verdict thresholds are still open in frontend/README.md. Without them the verdict card says Waiting forever. Will you pick the numbers, or should the session propose placeholders, such as CO2 bands at 800, 1000, 1400 and 2000 ppm?

You can make decisions. Ground it in opinions from meaningful sources on the Web, either using Exa or your own search tools.

> The AS7343-to-XYZ matrix is also open, so the Light tile can't show a colour temperature yet. Is -- acceptable for now? The blue-light verdict needs no matrix and can work today.

Yeah, just display `--`.

> Scope: History needs the Presto to store an hour and a day of readings, and the pressure trend needs three hours of them. Do you want all four pages at once, or Home and the engineering screen first?

I want you to design the whole thing, and that's why you're operating in goal mode - I'm aware this is a large-scope task. I'm sure we'll have to refine it, but let's at least have something to get started with.

Finally, and **IMPORTANT**: if you are unsure about anything or need to make sure that a decision is solid, _use the reasoning tools_. They're best invoked in a Fable subagent so that the most capable model interacts with them and returns the result.
