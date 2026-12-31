# -*- coding: utf-8 -*-
"""Output under :func:`random.seed` is a 1.x contract (#132): each call gives what 1.3.0.post3 gave.

:data:`GOLDEN` holds what ``v1.3.0.post3``'s :file:`lorem.py` returns for each of :data:`CALLS` under each seed,
with the next :func:`random.getrandbits` after it, so a change to how many draws a call makes fails as well.

"""

#: Test tier (#172): seeded output, a 1.x contract on every Python lorem supports.
__tier__ = 'ALL'

import itertools
import random
import unittest
from typing import Any, Callable, Dict, List

import lorem

islice = itertools.islice


def generate() -> List[str]:
    """Call each :class:`lorem.LoremGenerator` method."""
    gen = lorem.LoremGenerator(pool=('p', 'q', 'r'), dupe=2)
    return [gen.gen_word(), gen.gen_sentence(comma=(0, 1), word_range=(2, 3)),
            gen.gen_paragraph(comma=(0, 1), word_range=(1, 2), sentence_range=(2, 2))]


#: Representative calls of every public function.
CALLS = {
    'generator': generate,
    'word': lambda: list(islice(lorem.word(count=3), 7)),
    'word_func': lambda: list(islice(lorem.word(count=2, func='replace', args=('i', 'I')), 3)),
    'word_pool': lambda: list(islice(lorem.word(count=4, pool=('a', 'b', 'c')), 5)),
    'word_iter': lambda: list(islice(lorem.word(count=3, pool=iter(['a', 'b', 'c'])), 6)),
    'sentence': lambda: list(islice(lorem.sentence(count=2, word_range=(2, 4)), 3)),
    'sentence_comma': lambda: next(lorem.sentence(comma=(1, 3), word_range=(1, 3))),
    'sentence_default': lambda: next(lorem.sentence()),
    'paragraph': lambda: next(lorem.paragraph(word_range=(2, 3), sentence_range=(2, 3))),
    'paragraph_default': lambda: next(lorem.paragraph()),
    'paragraph_pool': lambda: list(islice(lorem.paragraph(count=2, comma=(0, 0), word_range=(1, 2),
                                                          sentence_range=(1, 2), pool=('x', 'y')), 3)),
    'get_word': lambda: lorem.get_word(count=(2, 5), sep='-'),
    'get_word_func': lambda: lorem.get_word(count=3, func=str.title, pool=['ab', 'cd']),
    'get_word_iter': lambda: lorem.get_word(count=3, pool=iter(['a', 'b', 'c'])),
    'get_sentence': lambda: lorem.get_sentence(),
    'get_sentence_range': lambda: lorem.get_sentence(count=(1, 3), sep='|', word_range=(2, 3)),
    'get_paragraph': lambda: lorem.get_paragraph(count=2, sep='/', word_range=(1, 2), sentence_range=(1, 2)),
}  # type: Dict[str, Callable[[], Any]]

#: What each call gives, and the next ``random.getrandbits(32)``, by seed.
GOLDEN = {
    0: {
        'generator': (['q', 'R q p.', 'R p. P, r.'], 3860481052),
        'get_paragraph': ('Consectetur ex, officia sed. Tempor./Velit.', 560468097),
        'get_sentence': ('Sed mollit aliquip velit ipsum.', 3449629565),
        'get_sentence_range': ('Occaecat nisi velit.|Ex reprehenderit.', 69617246),
        'get_word': ('in-ipsum-qui-proident-mollit', 430272795),
        'get_word_func': ('Ab Ab Cd', 1739178872),
        'get_word_iter': ('a c b', 173879092),
        'paragraph': ('Ex adipiscing. Enim pariatur duis. Quis qui ea, sint ullamco.', 1765833703),
        'paragraph_default': ('Laborum velit enim fugiat velit magna. Sit nulla aute irure nulla in. '
                              'Reprehenderit veniam labore ullamco elit incididunt duis. Ut ad minim eu '
                              'labore deserunt reprehenderit enim, culpa ad ipsum et voluptate excepteur do '
                              'cillum. Lorem qui sit id nostrud in dolor, ex labore labore cillum. Aute ex '
                              'quis esse laborum. Irure cillum irure ea, tempor ad consequat mollit enim '
                              'laboris excepteur. Nostrud esse sit quis sunt sunt, est duis aliquip ut '
                              'fugiat aliquip.', 3347335581),
        'paragraph_pool': (['Y.', 'Y. X.', 'Y.'], 1358054485),
        'sentence': (['Occaecat mollit ullamco.', 'Ex nisi.', 'Ex nisi.'], 3141722290),
        'sentence_comma': ('Sed.', 391769539),
        'sentence_default': ('Sed mollit aliquip velit ipsum.', 3449629565),
        'word': (['minim', 'quis', 'id', 'minim', 'quis', 'id', 'minim'], 1539983294),
        'word_func': (['occaecat', 'mollIt', 'occaecat'], 2089261940),
        'word_iter': (['a', 'c', 'b', 'a', 'c', 'b'], 173879092),
        'word_pool': (['b', 'a', 'c', 'c', 'b'], 2167613558),
    },
    1: {
        'generator': (['r', 'P r p.', 'Q q. R q, p.'], 3871601465),
        'get_paragraph': ('Do occaecat. Culpa laboris, laboris officia./Excepteur duis.', 2312748802),
        'get_sentence': ('Eu voluptate labore consectetur aliqua anim esse incididunt, ex nostrud '
                         'tempor eiusmod fugiat aliquip.', 1220455187),
        'get_sentence_range': ('Esse cupidatat reprehenderit.', 3634390239),
        'get_word': ('deserunt-nostrud-tempor', 1474644684),
        'get_word_func': ('Ab Cd Cd', 2127877499),
        'get_word_iter': ('b c a', 1095513148),
        'paragraph': ('Occaecat eiusmod aliquip. Voluptate dolor pariatur, officia ex sunt, laboris '
                      'quis irure.', 1271622434),
        'paragraph_default': ('Nostrud amet anim ex minim ad, in ut quis enim ad culpa. Occaecat sed commodo '
                              'duis cillum aute. Consequat aliquip amet anim nulla, pariatur cupidatat '
                              'deserunt minim magna elit. Laboris eiusmod nostrud duis ex consectetur amet. '
                              'Est voluptate cupidatat officia deserunt. Proident eu culpa consectetur culpa '
                              'anim ad. Officia officia aliquip deserunt quis sit officia adipiscing, '
                              'aliquip ea ipsum sit reprehenderit, voluptate occaecat deserunt laborum '
                              'exercitation ex adipiscing culpa.', 1375470614),
        'paragraph_pool': (['Y y. X.', 'X x. X y.', 'X x. X y.'], 3871601465),
        'sentence': ([
                         'Voluptate lorem enim, mollit qui amet nulla, ut non laboris.',
                         'Id do.',
                         'Id do.',
                     ], 4041622260),
        'sentence_comma': ('Eu voluptate labore.', 2180628982),
        'sentence_default': ('Eu voluptate labore consectetur aliqua anim esse incididunt, ex nostrud tempor '
                             'eiusmod fugiat aliquip.', 1220455187),
        'word': (['nisi', 'laboris', 'labore', 'nisi', 'laboris', 'labore', 'nisi'], 1340050970),
        'word_func': (['voluptate', 'lorem', 'voluptate'], 1647934407),
        'word_iter': (['b', 'c', 'a', 'b', 'c', 'a'], 1095513148),
        'word_pool': (['b', 'c', 'a', 'c', 'b'], 2095328386),
    },
}


class TestSeededOutput(unittest.TestCase):
    """Seeded output is reproducible, and is 1.3.0.post3's."""

    def test_golden(self) -> None:
        for seed, calls in GOLDEN.items():
            self.assertEqual(set(calls), set(CALLS))
            for name, expected in calls.items():
                with self.subTest(seed=seed, call=name):
                    random.seed(seed)
                    self.assertEqual((CALLS[name](), random.getrandbits(32)), expected)

    def test_reproducible(self) -> None:
        for name, call in CALLS.items():
            with self.subTest(call=name):
                random.seed('lorem')
                first = call()
                random.seed('lorem')
                self.assertEqual(call(), first)

    def test_seeds_differ(self) -> None:
        for name in ('word', 'sentence', 'paragraph', 'get_paragraph'):
            with self.subTest(call=name):
                self.assertNotEqual(GOLDEN[0][name], GOLDEN[1][name])


if __name__ == '__main__':
    unittest.main()
