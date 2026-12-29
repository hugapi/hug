import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/pages.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'page_image_test.dart' show field, project, tap;

const literal = {
  'kind': 'text',
  'properties': {
    'text': {'value': 'Shared instructions'},
  },
};
Data doc(String kind, bool partial) => {
  'name': 'gallery',
  'revision': 'saved',
  'settings': 'app.py',
  'shared': true,
  'readonly': 'Shared content',
  'page': {
    'name': 'gallery',
    'route': '/',
    'root': {
      'kind': 'column',
      'children': [
        literal,
        {
          'kind': kind,
          'properties': {
            'section': {'value': 'intro'},
            'arg.title': {'value': 'Tools'},
          },
        },
      ],
    },
  },
  'sections': [
    {
      'name': 'intro',
      'line': 4,
      if (kind == 'form_section')
        'writer': {'target': 'add', 'path': 'actions.py'},
      if (kind == 'table_section')
        'reader': {'target': 'recent', 'path': 'queries.py'},
      'partial': partial,
      'uses': [
        {
          'page': 'gallery',
          'path': [1],
        },
        if (!partial)
          {
            'page': 'loans',
            'path': [0, 1],
          },
      ],
      'root': {
        'kind': 'column',
        'children': [
          literal,
          {
            'kind': 'heading',
            'properties': {
              'parameter': {'value': 'title'},
            },
          },
        ],
      },
      'parameters': [
        {'name': 'title', 'heading': true, 'help': 'Use a descriptive title.'},
      ],
    },
  ],
};

Future<List<Data>> open(
  WidgetTester t, {
  String kind = 'section',
  bool partial = false,
  bool detach = false,
  bool guarded = false,
}) async {
  final sent = <Data>[];
  Future<Data> request(Data message) async {
    switch (message['op']) {
      case 'actors':
        return project;
      case 'open':
        return {
          ...doc(kind, partial),
          'edit_display': true,
          if (guarded)
            'actor': {'name': 'identify', 'path': 'app.py', 'line': 2},
        };
      case 'manage':
        sent.add(message);
        if (message['mode'] == 'review')
          return {
            'diff': '-Tools\n+New',
            'digest': 'verified',
            'review': ['Inspect every use.'],
          };
        throw const FormatException('Stale source.');
      default:
        throw StateError('Unexpected operation');
    }
  }

  await t.pumpWidget(
    MaterialApp(
      home: Builder(
        builder: (context) => Scaffold(
          body: TextButton(
            onPressed: () => editPages(context, request, project, target: 3),
            child: const Text('Open'),
          ),
        ),
      ),
    ),
  );
  await tap(t, 'Open');
  expect(find.text('Tools'), findsOneWidget);
  if (guarded || kind != 'section' || partial) {
    expect(find.text('Detach section'), findsNothing);
  }
  await tap(t, detach ? 'Detach section' : 'Edit shared section');
  expect(sent, isEmpty);
  return sent;
}

void main() {
  testWidgets('Share a mounted image and fixed link only with verified scope', (
    t,
  ) async {
    final photo = <String, dynamic>{
      'kind': 'image',
      'properties': {
        'path': {'value': '/art/map.png'},
        'alt': {'value': 'Workshop plan'},
      },
    };
    final link = <String, dynamic>{
      'kind': 'link',
      'properties': {
        'path': {'value': '/loans'},
        'label': {'value': 'Loans'},
      },
    };
    final root = <String, dynamic>{
      'kind': 'column',
      'children': [photo, link],
    };
    for (final good in [false, true]) {
      final page = doc('section', false);
      page.remove('readonly');
      page.remove('shared');
      page.remove('sections');
      page['page']['root']['children'] = [root];
      page['site_routes'] = [
        {'route': '/loans', 'name': 'loans', 'guarded': true},
      ];
      page['asset_prefixes'] = [good ? '/art' : '/ar'];
      await t.pumpWidget(
        MaterialApp(
          key: ValueKey(good),
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () => editPages(
                  context,
                  (message) async => switch (message['op']) {
                    'actors' => project,
                    'open' => page,
                    _ => throw StateError('Preview requested ${message["op"]}'),
                  },
                  project,
                  target: 3,
                ),
                child: const Text('Open'),
              ),
            ),
          ),
        ),
      );
      await tap(t, 'Open');
      expect(
        find.text('Create shared section'),
        good ? findsOneWidget : findsNothing,
      );
      if (good) {
        await tap(t, 'Create shared section');
        expect(find.text('Link · Loans · /loans'), findsOneWidget);
        expect(
          find.text('Image · Workshop plan · /art/map.png · Not loaded'),
          findsOneWidget,
        );
        expect(
          find.text('The destination checks access independently.'),
          findsOneWidget,
        );
      }
    }
  });

  testWidgets(
    'Detach previews the resolved placement and leaves the helper alone',
    (t) async {
      final sent = await open(t, detach: true);
      expect(find.text('Only gallery at 0.1 will change.'), findsOneWidget);
      expect(find.text('Tools'), findsOneWidget);
      expect(find.text('Shared instructions'), findsOneWidget);
      expect(find.text('loans · 0.0.1'), findsOneWidget);
      expect(find.text('gallery · 0.1'), findsNothing);
      await tap(t, 'Review Python');
      expect(sent.single, {
        'op': 'manage',
        'target': 3,
        'revision': 'saved',
        'mode': 'review',
        'operation': {
          'kind': 'detach_section',
          'path': [1],
        },
      });
      await tap(t, 'Back');
      await tap(t, 'Review Python');
      await tap(t, 'I reviewed the Python, access and effects.');
      await tap(t, 'Save changes');
      expect(sent.last['digest'], 'verified');
      expect(find.textContaining('Stale source.'), findsOneWidget);
    },
  );
  testWidgets('Guarded sections retain their existing edit scope', (t) async {
    final sent = await open(t, guarded: true);
    expect(sent, isEmpty);
  });

  for (final kind in ['section', 'form_section', 'table_section']) {
    testWidgets(
      'Follow a $kind across visible pages and reject stale placements',
      (t) async {
        final first = doc(kind, false);
        final root = first['page']['root'];
        final catalog = {
          'targets': [
            ...project['targets']!,
            {
              'name': 'loans',
              'file': 'app.py',
              'target': 5,
              'surfaces': ['page'],
            },
          ],
        };
        bool stale = false;
        bool guarded = false;
        final pages = <int>[];
        Future<Data> request(Data msg) async {
          if (msg['op'] == 'actors') return catalog;
          expect(msg['op'], 'open');
          pages.add(msg['target']);
          final second = msg['target'] == 5;
          return {
            ...first,
            if (stale) 'revision': 'changed',
            'site_routes': [
              {'name': 'gallery', 'route': '/', 'guarded': false},
              {'name': 'loans', 'route': '/loans', 'guarded': guarded},
            ],
            if (second) ...{
              'name': 'loans',
              'page': {
                'name': 'loans',
                'route': '/loans',
                'root': {
                  'kind': 'column',
                  'children': [root],
                },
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
        await tap(t, '2 visible placements');
        await tap(t, 'Show intro on loans · 0.0.1');
        expect(find.text('section intro · 0.0.1'), findsOneWidget);
        expect(pages, [3, 5]);
        await tap(t, '2 visible placements');
        stale = true;
        guarded = true;
        await tap(t, 'Show intro on gallery · 0.1');
        expect(find.textContaining('connection changed'), findsOneWidget);
        expect(pages, [3, 5, 3]);
        await tap(t, '2 visible placements');
        expect(find.textContaining('Show intro on'), findsNothing);
      },
    );
  }

  testWidgets(
    'one placement, explicit review digest, preserve edits on stale save',
    (t) async {
      final sent = await open(t);
      expect(find.text('Use a descriptive title.'), findsOneWidget);
      await t.enterText(field('Placement text'), 'New');
      await tap(t, 'Review Python');
      expect(sent.single, {
        'op': 'manage',
        'target': 3,
        'revision': 'saved',
        'mode': 'review',
        'operation': {
          'kind': 'set_section_argument',
          'parameter': 'title',
          'path': [1],
          'value': 'New',
        },
      });
      expect(
        t
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Save changes'),
            )
            .onPressed,
        isNull,
      );
      await tap(t, 'I reviewed the Python, access and effects.');
      await tap(t, 'Save changes');
      expect(sent.last, {
        ...sent.first,
        'mode': 'save',
        'acknowledged': true,
        'digest': 'verified',
      });
      expect(find.textContaining('Stale source.'), findsOneWidget);
      expect(find.text('New'), findsOneWidget);
    },
  );
  testWidgets(
    'shared literal paths start at the definition, each draft stays separate',
    (t) async {
      final sent = await open(t);
      await tap(t, 'All placements');
      expect(find.text('loans · 0.0.1'), findsOneWidget);
      await t.enterText(field('Shared text'), 'Shared update');
      await tap(t, 'Review Python');
      expect(sent.single['operation'], {
        'kind': 'set_section_text',
        'section': 'intro',
        'path': [0],
        'value': 'Shared update',
      });
      await tap(t, 'Back');
      await tap(t, 'Make an input');
      expect(find.text('Saved text · Shared instructions'), findsOneWidget);
      await t.enterText(field('New input name'), 'instructions');
      await tap(t, 'Review Python');
      expect(sent.last['operation'], {
        'kind': 'parameterize_section',
        'section': 'intro',
        'path': [0],
        'parameter': 'instructions',
      });
      await tap(t, 'Back');
      await tap(t, 'All placements');
      expect(find.text('Shared update'), findsOneWidget);
    },
  );
  for (final kind in ['form_section', 'table_section', 'section']) {
    testWidgets('$kind with restricted edits only permits the call title', (
      t,
    ) async {
      final sent = await open(t, kind: kind, partial: kind == 'section');
      expect(find.text('All placements'), findsNothing);
      expect(find.text('Make an input'), findsNothing);
      await t.enterText(field('Placement text'), ' ');
      await tap(t, 'Review Python');
      expect(sent, isEmpty);
      expect(find.textContaining('Enter heading text.'), findsOneWidget);
    });
  }
}
