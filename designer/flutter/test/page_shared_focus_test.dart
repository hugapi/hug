import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/pages.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'launch_actions_test.dart' show Session;
import 'page_image_test.dart' show project, tap;
import 'page_section_test.dart' show doc;
import 'page_run_review_test.dart' show actor;

Data saved() {
  final page = doc('form_section', false);
  final definition = page['sections'].first;
  page['actor'] = actor;
  definition['root']['children'][0] = {
    'kind': 'heading',
    'properties': {
      'parameter': {'value': 'title'},
    },
  };
  definition['writer'] = {
    'node': [1],
    'target': 'add',
    'path': 'actions.py',
    'line': 4,
    'receives_actor': true,
  };
  page['controls'] = [
    {
      ...definition['writer'] as Data,
      'kind': 'form',
      'node': [1, 1],
    },
  ];
  definition['root']['children'][1] = {
    'kind': 'form',
    'target': 'add',
    'fields': ['note'],
    'properties': {
      'key': {'value': 'entry'},
    },
    'preview_inputs': [
      {'name': 'note', 'control': 'text', 'required': true},
    ],
  };
  return page;
}

Future<Session> open(WidgetTester t, Data page) async {
  final session = Session();
  Future<Data> request(Data m) async => switch (m['op']) {
    'actors' => project,
    'open' => page,
    _ => session.call(m),
  };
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
  return session;
}

void main() {
  testWidgets('Review keyed table and heading at the guarded use', (t) async {
    final page = saved();
    final definition = page['sections'].first;
    definition['reader'] = definition.remove('writer');
    definition['root']['children'][1]['kind'] = 'table';
    page['page']['root']['children'][1]['kind'] = 'table_section';
    page['controls'].first['kind'] = 'table';
    final s = await open(t, page);
    for (final (index, kind) in [(0, 'heading'), (1, 'table')]) {
      final path = '0.1.$index';
      s.review = {
        'name': 'gallery',
        'file': 'app.py',
        'target': 3,
        'kind': 'flutter_web',
        'approval': 'once',
        'sign_in': true,
        'focus_node': path,
        'route': '/',
        'page_context': {
          'actor': actor,
          'revision': 'saved',
          'opaque': false,
          'focus': {
            'kind': kind,
            'target': index == 1 ? 'add' : null,
            'binding': null,
            'key': index == 1 ? 'entry' : null,
            'section': 'intro',
          },
        },
      };
      await tap(t, 'Run from component $path');
      await tap(t, 'Browser');
      expect(s.calls.last['focus_node'], path);
      expect(find.text('Trust and run'), findsOneWidget);
      await tap(t, 'Cancel');
    }
  });

  testWidgets(
    'Comparison selects the shared input at this use without editing its definition',
    (t) async {
      final s = await open(t, saved());
      await tap(t, 'Compare page sizes');
      await tap(t, 'Select layer');
      final entry = find.textContaining('field note · ');
      expect(entry, findsOneWidget);
      final title = t.widget<Text>(entry).data!;
      expect(title, contains('form add · 0.1.1'));
      await tap(t, title);
      await tap(t, 'Show in page');
      expect(
        find.text('Run from component 0.1.1 · field note'),
        findsOneWidget,
      );
      expect(find.text('Run from component 0.1'), findsOneWidget);
      expect(find.text('Edit shared section'), findsOneWidget);
      expect(s.calls, isEmpty);
    },
  );

  for (final (choice, suffix) in [
    ('Whole form', ''),
    ('Field · note', '/field/note'),
    ('Submit button', '/action'),
    ('Result', '/result'),
  ]) {
    testWidgets(
      'Shared form focuses $choice within this call, only after review',
      (t) async {
        final s = await open(t, saved());
        expect(find.text('Run from component 0.1'), findsOneWidget);
        expect(find.text('Edit shared section'), findsOneWidget);
        if (suffix.isNotEmpty) {
          await tap(t, 'Run focus · Whole form ▾');
          await tap(t, choice);
        }
        expect(s.calls, isEmpty);
        final label =
            'Run from component 0.1.1${suffix.isEmpty ? '' : ' · ${suffix.substring(1).replaceAll('/', ' ')}'}';
        for (final valid in [false, true]) {
          s.review = {
            'name': 'gallery',
            'file': 'app.py',
            'target': 3,
            'kind': 'flutter_web',
            'approval': 'once',
            'sign_in': true,
            'focus_node': '0.1.1$suffix',
            'route': '/',
            'page_context': {
              'actor': actor,
              'revision': 'saved',
              'opaque': false,
              'focus': {
                'kind': 'form',
                'target': 'add',
                'binding': null,
                'key': 'entry',
                'section': valid ? 'intro' : 'another',
                if (suffix.isNotEmpty) 'part': suffix.split('/')[1],
                if (suffix.contains('field')) 'field': 'note',
              },
            },
          };
          await tap(t, label);
          await tap(t, 'Browser');
          expect(s.calls.last['focus_node'], '0.1.1$suffix');
          expect(
            find.text('Trust and run'),
            valid ? findsOneWidget : findsNothing,
          );
          if (valid)
            expect(
              find.textContaining('in section intro · key entry'),
              findsOneWidget,
            );
          await tap(t, valid ? 'Cancel' : 'Close');
        }
        expect(s.operations, [
          'runstatus',
          'runreview',
          'runstatus',
          'runreview',
        ]);
      },
    );
  }
  testWidgets(
    'Public shared writer uses the saved placement without a provider',
    (t) async {
      final page = saved()
        ..remove('actor')
        ..remove('controls');
      page['sections'].first['writer']['receives_actor'] = false;
      final s = await open(t, page);
      expect(find.text('Run from component 0.1.1'), findsOneWidget);
      expect(s.calls, isEmpty);
    },
  );
  for (final reason in [
    'scope',
    'key',
    'provider',
    'placement',
    'target',
    'node',
    'opaque',
  ]) {
    testWidgets('No shared form focus without verified $reason', (t) async {
      final page = saved();
      final def = page['sections'].first;
      switch (reason) {
        case 'scope':
          page['controls'].first['node'] = [0, 1];
        case 'key':
          def['root']['children'][1]['properties'].remove('key');
        case 'provider':
          page.remove('actor');
        case 'placement':
          def['uses'].removeAt(0);
        case 'target':
          def['writer']['target'] = 'other';
        case 'node':
          def['writer']['node'] = [99];
        case 'opaque':
          def['root']['children'][1]['preview_inputs'] = [
            {'name': 'note'},
          ];
      }
      final s = await open(t, page);
      expect(find.text('Run from component 0.1'), findsOneWidget);
      expect(find.textContaining('Run focus'), findsNothing);
      expect(s.calls, isEmpty);
    });
  }
}
