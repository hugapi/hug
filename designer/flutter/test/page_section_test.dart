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
}) async {
  final sent = <Data>[];
  Future<Data> request(Data message) async {
    switch (message['op']) {
      case 'actors':
        return project;
      case 'open':
        return doc(kind, partial);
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
  await tap(t, 'Edit shared section');
  expect(sent, isEmpty);
  return sent;
}

void main() {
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
