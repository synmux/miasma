# Prompt scratchpad

> [!CAUTION]
> These are _not_ instructions to a live Claude (or other AI model) session. It is a scratchpad for humans only. Ignore this file.

## UX design

You're running in a cloud session, so you won't have access to the Presto. That's fine. If you need to add notes for a local instance to try later to validate claims, create a file CLOUD.md and commit it with details - I'll make sure they get tested by a local instance _with_ a Presto attached. Just make best efforts without device validation and we can come back to any bugs later, or git revert and do the whole job again locally and I'll figure out another way of getting the design system to you.

The reason you're in a cloud session is so that you have access to the `miasma` design system, managed by Claude and with artifacts in `frontend/`.

Your goal: build the actual pretty UX. Add a feature whereby five quick taps passes the user into an engineering screen, which is essentially the screen we have now. Raw data from the sensors. When we implement wi-fi and network connectivity it will also have data from that, but that's down the road. Return to the main UI on the next tap. Do not time out of the engineering screen.

The design system should have all you need to know about how it wants things to look. Feel free to ask questions, but do so _early_ so that you can basically be left alone to get on with it.
