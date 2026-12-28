import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/pages.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'page_image_test.dart' show tap;

final catalog = {
  'targets': [
    {
      'name': 'gallery',
      'file': 'pkg/app.py',
      'target': 3,
      'surfaces': ['page'],
    },
    {
      'name': 'later',
      'file': 'app.py',
      'target': 9,
      'surfaces': ['page'],
    },
    {
      'name': 'later',
      'file': 'pkg/app.py',
      'target': 5,
      'surfaces': ['page'],
    },
  ],
};
const link = {
  'kind': 'link',
  'properties': {
    'label': {'value': 'Next'},
    'path': {'value': '/later'},
  },
};
const home = {'name': 'gallery', 'route': '/', 'guarded': false};
const later = {'name': 'later', 'route': '/later', 'guarded': false};
const incoming = {
  'name': 'gallery',
  'route': '/',
  'kind': 'link',
  'node': '0.0',
};

Future<void> openPages(WidgetTester t, Data change, {bool back = false}) async {
  final opened = <int>[];
  Future<Data> request(Data msg) async {
    if (msg['op'] == 'actors') return catalog;
    expect(msg['op'], 'open');
    final target = msg['target'] as int;
    opened.add(target);
    final page = target == 3 ? home : later;
    return {
      'name': page['name'],
      'revision': 'original',
      'settings': 'app.py',
      'site_routes': [home, later],
      'page': {
        ...page,
        'root': target == 3
            ? {
                'kind': 'column',
                'children': [link, link],
              }
            : {
                'kind': 'heading',
                'properties': {
                  'text': {'value': 'Later'},
                },
              },
      },
      if (target == 5)
        'incoming_navigation': [
          incoming,
          {...incoming, 'node': '0.1'},
        ],
      if (opened.length > 1) ...change,
    };
  }

  await t.pumpWidget(
    MaterialApp(
      home: Builder(
        builder: (context) => Scaffold(
          body: TextButton(
            onPressed: () =>
                editPages(context, request, catalog, target: back ? 5 : 3),
            child: const Text('Open'),
          ),
        ),
      ),
    ),
  );
  await tap(t, 'Open');
  final jump = back
      ? find.text('Show link from gallery · 0.0')
      : find.text('Design later · /later').first;
  await t.ensureVisible(jump);
  await t.pumpAndSettle();
  await t.tap(jump);
  await t.pumpAndSettle();
  expect(opened, back ? [5, 3] : [3, 5]);
}

void main() {
  for (final shared in [false, true]) {
    final reviewLabel = shared
        ? 'Review protected link · /later'
        : 'Review protected link';
    for (final outcome in [
      'ready',
      'same',
      'changed on jump',
      'revision',
      'guard',
      'scope',
      'recovery',
      'moved',
      if (shared) 'missing',
    ]) {
      testWidgets(
        'Separate protected link review requires both saved routes · $outcome · shared=$shared',
        (t) async {
          var inventory = 0;
          final opened = <int>[];
          Future<Data> request(Data msg) async {
            if (msg['op'] == 'actors') {
              inventory++;
              if (inventory > 1 && outcome == 'scope')
                return {
                  'targets': (catalog['targets'] as List).take(2).toList(),
                };
              if (inventory > 1 && outcome == 'recovery')
                return {
                  ...catalog,
                  'recovery': [<String, dynamic>{}],
                };
              return catalog;
            }
            expect(msg['op'], 'open');
            final id = msg['target'] as int;
            opened.add(id);
            final destination = id == 5;
            final selected = destination ? later : home;
            return {
              'name': selected['name'],
              'settings': 'app.py',
              if (!destination || outcome != 'guard')
                'actor': {
                  'name':
                      destination &&
                          outcome != 'same' &&
                          (outcome != 'changed on jump' || opened.length == 4)
                      ? 'check'
                      : 'first',
                  'path': 'policy.py',
                  'line': 8,
                },
              'revision': destination && outcome == 'revision'
                  ? 'new'
                  : 'original',
              if (!destination &&
                  shared &&
                  !(inventory > 1 && outcome == 'missing'))
                'sections': [
                  {
                    'name': 'guide',
                    'line': 2,
                    'root': {
                      'kind': 'column',
                      'children': [link, link],
                    },
                  },
                ],
              'site_routes': [
                {...home, 'guarded': true},
                {...later, 'guarded': true},
              ],
              'page': {
                'route': selected['route'],
                'root': destination
                    ? {'kind': 'column', 'children': []}
                    : {
                        'kind': 'column',
                        'children': [
                          if (inventory > 1 && outcome == 'moved')
                            {'kind': 'column', 'children': []},
                          if (shared)
                            {
                              'kind': 'section',
                              'properties': {
                                'section': {'value': 'guide'},
                              },
                            }
                          else
                            link,
                        ],
                      },
              },
            };
          }

          await t.pumpWidget(
            MaterialApp(
              home: Builder(
                builder: (context) => Scaffold(
                  body: TextButton(
                    onPressed: () =>
                        editPages(context, request, catalog, target: 3),
                    child: const Text('Open'),
                  ),
                ),
              ),
            ),
          );
          await tap(t, 'Open');
          expect(find.textContaining('Design later'), findsNothing);
          await tap(t, reviewLabel);
          expect(
            opened,
            outcome == 'recovery'
                ? [3]
                : ['scope', 'moved', 'missing'].contains(outcome)
                ? [3, 3]
                : [3, 3, 5],
          );
          if (outcome == 'same' || outcome == 'changed on jump') {
            expect(find.text('Provider first · policy.py'), findsOneWidget);
            expect(find.text('Start at /'), findsOneWidget);
            await tap(t, 'Start at /later');
            expect(
              find.textContaining('Run opens this saved page separately'),
              findsOneWidget,
            );
            await tap(t, 'Start at /');
            await tap(t, 'Design later · /later');
            expect(opened, [3, 3, 5, 5]);
            expect(
              find.textContaining('connection changed on disk'),
              outcome == 'same' ? findsNothing : findsOneWidget,
            );
            return;
          }
          expect(find.text('Design later · /later'), findsNothing);
          expect(find.text('Start at /'), findsNothing);
          if (outcome == 'ready') {
            expect(find.text('Provider check · policy.py'), findsOneWidget);
            expect(
              find.descendant(
                of: find.byType(AlertDialog),
                matching: find.text('Run app'),
              ),
              findsOneWidget,
            );
          } else {
            expect(
              find.textContaining('protected link changed'),
              findsOneWidget,
            );
            expect(find.text('Provider check · policy.py'), findsNothing);
          }
          await tap(t, 'Back to link');
          expect(find.text(reviewLabel), findsOneWidget);
        },
      );
    }
  }
  testWidgets(
    'Repeated links stay in the selected package and focus the chosen source',
    (t) async {
      await openPages(t, {});
      expect(find.textContaining('connection changed on disk'), findsNothing);
      await tap(t, 'Show link from gallery · 0.1');
      expect(
        Focus.of(t.element(find.text('link /later · 0.1'))).hasPrimaryFocus,
        isTrue,
      );
      expect(find.textContaining('connection changed on disk'), findsNothing);
    },
  );

  for (final (problem, change) in <(String, Data)>[
    (
      'missing selected address',
      {
        'incoming_navigation': [
          {...incoming, 'node': '0.1'},
        ],
      },
    ),
    (
      'other origin name',
      {
        'incoming_navigation': [
          {...incoming, 'name': 'alias'},
        ],
      },
    ),
    (
      'ambiguous placement',
      {
        'incoming_navigation': [incoming, incoming],
      },
    ),
  ]) {
    testWidgets('Reject a second link with the same route but $problem', (
      t,
    ) async {
      await openPages(t, change);
      expect(find.textContaining('connection changed on disk'), findsOneWidget);
    });
  }
  for (final back in [true, false]) {
    for (final (problem, change) in <(String, Data)>[
      ('revision', {'revision': 'replacement'}),
      (
        'provider',
        {
          'site_routes': [
            home,
            {...later, 'guarded': true},
          ],
        },
      ),
      (
        'ambiguous route',
        {
          'site_routes': [
            home,
            later,
            {...later, 'name': 'alias'},
          ],
        },
      ),
      (
        'scope',
        {
          'site_routes': [home],
        },
      ),
    ]) {
      testWidgets(
        'Reject changed $problem on ${back ? "incoming" : "forward"} jump',
        (t) async {
          await openPages(t, change, back: back);
          expect(
            find.textContaining('connection changed on disk'),
            findsOneWidget,
          );
          if (back)
            expect(
              Focus.of(t.element(find.text('link /later · 0.0')))
                  .hasPrimaryFocus,
              isFalse,
            );
        },
      );
    }
  }
}
