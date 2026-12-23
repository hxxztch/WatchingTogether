"""Names allowed at the start of a single user request. No action runs here."""

NAME = r'(?:小八|(?:月见)?八千代)'

# Notes and deletion requests only open a review on this device. Accept the
# name without punctuation too, so “小八记住：…” cannot become a chat turn.
LOCAL_ADDRESS = NAME + r'[，,、！!~～\s]*'
LOCAL_START = r'^(?:' + LOCAL_ADDRESS + r')?'

# Bare 八千代 is an existing shortcut. Require a separator for the additional
# names before an operation or a web query. A quoted line must stay a quote.
COMMAND_START = r'^(?:八千代[，,、\s]*|(?:月见八千代|小八)(?:[ \t]*[，,][ \t]*|[ \t]+))?'
