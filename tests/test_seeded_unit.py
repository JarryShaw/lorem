# -*- coding: utf-8 -*-
"""Output under :func:`random.seed` is a 2.x contract (#185): each call gives what 2.0.0 gives.

The contract holds on the same Python, with an ordered pool and a deterministic ``func``, as each of :data:`CALLS`
has. :data:`GOLDEN` holds what each returns under each seed, with the next :func:`random.getrandbits` after it,
so a change to how many draws a call makes fails as well.

"""

from __future__ import annotations

#: Test tier (#172): seeded output, a 2.x contract on each Python lorem supports.
__tier__ = 'ALL'

import itertools
import random
import unittest
from typing import Any, Callable, Dict, Iterable, List

import lorem

islice = itertools.islice


def generate(pool: Iterable[str] = ('p', 'q', 'r')) -> List[str]:
    """Call each :class:`lorem.LoremGenerator` method, with ``dupe=2``."""
    gen = lorem.LoremGenerator(pool=pool, dupe=2)
    return [gen.gen_word(), gen.gen_sentence(comma=(0, 1), word_range=(2, 3)),
            gen.gen_paragraph(comma=(0, 1), word_range=(1, 2), sentence_range=(2, 2))]


#: Representative calls of every public function.
CALLS = {
    'generator': generate,
    'generator_iter': lambda: generate(iter(('p', 'q', 'r'))),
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
        'generator': (['q', 'R q p, r p p.', 'P r. Q q.'], 1332073689),
        'generator_iter': (['q', 'R q p, r p p.', 'P r. Q q.'], 1332073689),
        'get_paragraph': ('Sed. Mollit./Aliquip velit, ipsum ullamco, excepteur. Anim cillum, nostrud, '
                          'proident exercitation.', 3498108526),
        'get_sentence': ('Sed mollit aliquip velit ipsum.', 3449629565),
        'get_sentence_range': ('Fugiat exercitation et, ipsum labore velit, est minim.|Culpa excepteur veniam, '
                               'aliquip anim cillum, nisi nulla.', 2351240810),
        'get_word': ('fugiat-exercitation-et-ipsum-labore', 4265854110),
        'get_word_func': ('Ab Cd Ab', 173879092),
        'get_word_iter': ('a c b', 173879092),
        'paragraph': ('Sed mollit. Aliquip velit. Ipsum ullamco excepteur, anim cillum nostrud, proident '
                      'exercitation.', 1294704107),
        'paragraph_default': ('Sed mollit aliquip velit ipsum. Ullamco excepteur anim cillum nostrud proident '
                              'exercitation. Est fugiat occaecat cupidatat, tempor ad veniam adipiscing non '
                              'minim do dolor. Duis voluptate elit laboris consequat officia culpa. Labore '
                              'reprehenderit enim amet nisi quis, consectetur lorem irure ut magna aute, nulla '
                              'ea commodo sit. Deserunt laborum esse id eiusmod qui eu in, incididunt dolore '
                              'aliqua ex sunt pariatur et sint. Esse est ipsum fugiat. Reprehenderit cillum '
                              'nulla adipiscing nisi, ad eiusmod mollit irure incididunt, proident minim '
                              'aliquip consequat. Ullamco nostrud qui in do tempor ex voluptate, officia enim '
                              'sit aute excepteur pariatur duis eu, sed non consectetur commodo sint amet id '
                              'dolore.', 2923108076),
        'paragraph_pool': (['X y. X y.', 'X y.', 'X. Y.'], 424185324),
        'sentence': ([
                         'Sed mollit.',
                         'Aliquip velit ipsum ullamco, excepteur anim.',
                         'Cillum nostrud, proident exercitation est fugiat.',
                     ], 4286255502),
        'sentence_comma': ('Sed, mollit aliquip velit.', 1924014660),
        'sentence_default': ('Sed mollit aliquip velit ipsum.', 3449629565),
        'word': (['sed', 'mollit', 'aliquip', 'velit', 'ipsum', 'ullamco', 'excepteur'], 1024847607),
        'word_func': (['sed', 'mollIt', 'alIquIp'], 1024847607),
        'word_iter': (['a', 'c', 'b', 'c', 'b', 'a'], 4146640122),
        'word_pool': (['a', 'c', 'b', 'c', 'b'], 4146640122),
    },
    1: {
        'generator': (['r', 'P r p, q q r.', 'Q, p q. P r, q.'], 109289145),
        'generator_iter': (['r', 'P r p, q q r.', 'Q, p q. P r, q.'], 109289145),
        'get_paragraph': ('Eu voluptate, labore, consectetur aliqua. Anim esse, incididunt ex, nostrud./Tempor '
                          'eiusmod. Fugiat aliquip, consequat, ea culpa.', 2357072719),
        'get_sentence': ('Eu voluptate labore consectetur aliqua anim esse incididunt, ex nostrud tempor '
                         'eiusmod fugiat aliquip consequat ea.', 3564976141),
        'get_sentence_range': ('Esse cupidatat reprehenderit, aliquip eiusmod anim.', 3634390239),
        'get_word': ('esse-cupidatat-reprehenderit', 1302957853),
        'get_word_func': ('Cd Ab Cd', 1095513148),
        'get_word_iter': ('b c a', 1095513148),
        'paragraph': ('Eu voluptate labore, consectetur aliqua, anim esse incididunt. Ex nostrud tempor, '
                      'eiusmod fugiat aliquip, consequat ea. Culpa non magna.', 3194298828),
        'paragraph_default': ('Eu voluptate labore consectetur aliqua anim esse incididunt, ex nostrud tempor '
                              'eiusmod fugiat aliquip consequat ea. Culpa non magna dolor nisi, sit sunt '
                              'occaecat est sed veniam. Enim cupidatat minim ut qui ipsum irure nulla, elit '
                              'officia laborum do duis reprehenderit ad lorem. Excepteur proident adipiscing '
                              'velit aute deserunt et, mollit id exercitation ullamco, in cillum dolore amet '
                              'pariatur quis sint. Laboris commodo magna sed amet, reprehenderit pariatur '
                              'mollit sit aliquip consectetur laboris, laborum enim elit deserunt dolor fugiat '
                              'lorem. Ut commodo minim esse ea tempor, dolore cupidatat cillum excepteur duis '
                              'nulla. Et ad do occaecat, irure sint veniam eiusmod aliqua id adipiscing in, '
                              'qui velit ipsum consequat aute incididunt ullamco exercitation. Anim sunt '
                              'voluptate non proident nostrud labore est, culpa nisi ex eu quis officia '
                              'proident. Laboris incididunt occaecat voluptate, eiusmod magna aute id fugiat, '
                              'eu nulla reprehenderit nostrud ullamco deserunt est. Cupidatat ex pariatur '
                              'aliquip et mollit in excepteur, ut consectetur sit elit commodo enim ipsum, qui '
                              'irure consequat officia ea esse sint cillum.', 3574464663),
        'paragraph_pool': (['Y.', 'X x. Y.', 'X. Y.'], 1143881027),
        'sentence': ([
                         'Eu voluptate labore consectetur, aliqua anim esse incididunt, ex nostrud tempor.',
                         'Eiusmod fugiat aliquip consequat, ea culpa, non magna dolor.',
                         'Nisi sit sunt, occaecat est sed, veniam enim cupidatat minim.',
                     ], 1689440956),
        'sentence_comma': ('Eu voluptate labore, consectetur aliqua anim, esse incididunt, ex nostrud '
                           'tempor.', 3564976141),
        'sentence_default': ('Eu voluptate labore consectetur aliqua anim esse incididunt, ex nostrud tempor '
                             'eiusmod fugiat aliquip consequat ea.', 3564976141),
        'word': (['eu', 'voluptate', 'labore', 'consectetur', 'aliqua', 'anim', 'esse'], 3846467028),
        'word_func': (['eu', 'voluptate', 'labore'], 3846467028),
        'word_iter': (['b', 'c', 'a', 'c', 'a', 'b'], 2127877499),
        'word_pool': (['b', 'c', 'a', 'c', 'a'], 2127877499),
    },
}


class TestSeededOutput(unittest.TestCase):
    """Seeded output is reproducible, and is 2.0.0's."""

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
