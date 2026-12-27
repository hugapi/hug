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
