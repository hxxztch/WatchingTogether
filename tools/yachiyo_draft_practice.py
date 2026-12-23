"""Public, paired practice topics. Never inspect a rewrite, vote, memory or chat."""
from hashlib import sha256
import json


def _signature(deck, left, right):
    cases = [(key, deck[key]['ask'], deck[key].get('prior', [])) for key in (left, right)]
    encoded = json.dumps(cases, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return sha256(encoded).hexdigest()[:20]


def practice_pair(book_key, first_turn, deck):
    """Return a lesson and two public IDs only if the book, both prompts and context match."""
    row = PAIRS.get(book_key, {}).get(first_turn)
    if not row:
        return ()
    lesson, left, right, stamp = row
    if left not in deck or right not in deck or _signature(deck, left, right) != stamp:
        return ()
    return lesson, left, right


# Keyed by the printed booklet and the first turn of its scene. A new book or a
# changed practice prompt needs human review before reusing the correspondence.
PAIRS = {
    # Book 01
    '9c9ea43a9983ea875a3c6021d94290b9995a00467d501be327d6a9f3a295b020': {
        '01': ('L16', 'X104', 'X109', '085047d8d32817eb32b6'),
        '04': ('L13', 'X82', 'X89', '77cabf341c7c9db7840e'),
        '07': ('L13', 'X83', 'X84', 'aafc34ef9e8c61dea5d3'),
        '10': ('L31', 'X299', 'X304', 'f7339514c302028042d4'),
        '13': ('L13', 'X86', 'X89', 'e9ec19020d2483ab7cf0'),
        '16': ('L27', 'X241', 'X252', '5fdc21c0efc7c2418b4d'),
        '19': ('L21', 'X149', 'X152', 'df86b6bd8b092d2048a8'),
        '22': ('L21', 'X151', 'X153', '186aae299fa69a2bcf45'),
        '25': ('L24', 'X193', 'X200', '431bb3a11c4dff0e503b'),
        '28': ('L24', 'X205', 'X208', 'a7d688908aa5246c2b72'),
        '31': ('L32', 'X309', 'X315', '08e5fcbe833a89637699'),
        '34': ('L32', 'X308', 'X316', '6ae1429eb3a58858c909'),
        '37': ('L19', 'X126', 'X128', '9ac5109e58862ab267f7'),
        '40': ('L30', 'X286', 'X295', '95c52c8d762a3d6be492'),
        '46': ('L44', 'X402', 'X403', '0d57e317a6e3997960f0'),
        '49': ('L22', 'X157', 'X165', '4d06aabbbdf2bcadcb5e'),
        '52': ('L11', 'X61', 'X64', '1b9f247526a1af8c2c47'),
        '55': ('L14', 'X96', 'X97', '3abe6eddea71457638aa'),
        '58': ('L14', 'X95', 'X92', '84349dc363467b5ebb58'),
        '61': ('L34', 'X327', 'X333', '0d5b15a87b5e3f3097cd'),
        '64': ('L29', 'X276', 'X283', '052ef709c6e1fded7545'),
        '67': ('L28', 'X263', 'X264', 'f037640a76d006d8adfb'),
        '70': ('L27', 'X248', 'X258', '6230330f55b8cdc43742'),
    },
    # Book 02
    'c54d24b01fac31a2daaacbf5364434ca05a4fa13bf6357e0036c9b69445959b6': {
        '01': ('L30', 'X285', 'X294', 'ac6fd433c33fcdaeba74'),
        '04': ('L44', 'X401', 'X399', '05f1b9a19f45bfca0ce0'),
        '07': ('L24', 'X194', 'X200', '0e8fe1e477d6c44dfff2'),
        '10': ('L21', 'X148', 'X152', '973e55eb5064d2338789'),
        '13': ('L45', 'X405', 'X408', 'd330bd9e376ac09f92b6'),
        '16': ('L22', 'X157', 'X165', '4d06aabbbdf2bcadcb5e'),
        '19': ('L48', 'X424', 'X425', '9a7d74f2f37a4acaf2f6'),
        '22': ('L49', 'X430', 'X432', 'f9aa53c6f14976994cee'),
        '25': ('L14', 'X101', 'X97', 'b8ac701f069b380da325'),
        '28': ('L29', 'X276', 'X283', '052ef709c6e1fded7545'),
        '31': ('L31', 'X297', 'X303', 'c92a1c40bc92efef56a7'),
        '37': ('L21', 'X151', 'X154', 'd8e80f0cec5c7e49d61b'),
        '40': ('L28', 'X262', 'X272', '9292cc577a84a6836145'),
        '43': ('L46', 'X412', 'X413', '859bb2fa75dbbabd90fa'),
        '46': ('L27', 'X248', 'X258', '6230330f55b8cdc43742'),
    },
}
