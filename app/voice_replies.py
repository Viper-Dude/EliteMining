"""Spoken and text overlay answers to VoiceAttack requests about a numbered list (Nearest and Sell My Hold)."""
import announcer
from localization import t


def voice_reply(app, speech, overlay=None):
    """Answer a voice request. The overlay follows its own settings; Voice Feedback
    silences only the spoken part."""
    # Wide enough to keep each option on one line at the larger text sizes
    app.text_overlay.show_message(overlay or speech, wrap_width=1300)
    if app.toggle_vars["Voice Feedback"].get():
        announcer.say(speech)


def reply_not_listed(app, option, last):
    key = 'ring_finder.nearest_only_one' if last == 1 else 'ring_finder.nearest_not_listed'
    voice_reply(app, t(key).format(option=option, last=last))


def plot_option_in_game(app, option, system):
    """Plot to a listed option in the Galaxy Map. Speech leaves out the system name, which it gets wrong."""
    text = t('route.voice_plotting').format(option=option)
    app.route_tab.plot_in_game(system, notify=lambda problem: voice_reply(app, problem),
                               on_sent=lambda: voice_reply(app, text, f"{text}: {system}"))


def reply_planning(app, option, systems, problem):
    """Answer a request to plot in the Route tab. problem is why it could not start, if it couldn't."""
    if problem:
        voice_reply(app, problem)
        return
    text = t('route.voice_planning').format(option=option)
    voice_reply(app, text, f"{text}: {' → '.join(systems)}")
