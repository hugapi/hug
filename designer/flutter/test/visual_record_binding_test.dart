import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_binding.dart';
import 'package:hug_studio_flutter/visual_design.dart';
import 'package:material_ui/material_ui.dart';

const spec = <String, dynamic>{
  'path': 'activities.py',
  'record': 'Activity',
  'writer': 'create_activity',
  'reader': 'activities',
  'parameter': 'activity',
  'timestamp': 'timestamp',
  'fields': [
    {'name': 'title', 'kind': 'str'},
  ],
};
const file = 'work.py', write = '$file:post', read = '$file:recent';
const pair = {write, read};

Data source({bool sketch = false}) {
  final module = sketch ? 'activities.py' : file;
  final writer = sketch ? 'create_activity' : 'post',
      reader = sketch ? 'activities' : 'recent';
  return jsonDecode(
    jsonEncode({
      'version': 1,
      'scope': module,
      'editable': true,
      'revision': sketch ? '' : 'current',
      if (sketch) ...{
        'sketch': true,
        'attach_only': true,
        'unfinished': {'name': writer, 'body_line': 18},
      },
      'targets': ['$module:$writer', '$module:$reader'],
      'layout': 'grid',
      'preference': 'inherit',
      'order': [],
      'appearance': [
        {'scope': module, 'rules': {}},
      ],
      'tools': {
        '$module:$writer': {
          'target': 0,
          'name': writer,
          'title': 'Post',
          'button': 'Post',
          'fields': [
            {
              'name': 'activity.title',
              'label': 'Title',
              'type': 'str',
              'control': 'text',
              'required': true,
              'choices': [],
            },
          ],
          'record': {'name': 'Activity', 'parameter': 'activity'},
        },
        '$module:$reader': {
          'target': 1,
          'name': reader,
          'title': 'Recent',
          'button': 'Read',
          'fields': [],
        },
      },
      'results': {
        '$module:$reader': {
          'record': 'Activity',
          'columns': ['title', 'timestamp'],
          'fields': [
            {'name': 'title', 'kind': 'str'},
            {'name': 'timestamp', 'kind': 'datetime'},
          ],
          'output_only': ['timestamp'],
          'passive_after': ['$module:$writer'],
        },
      },
      'design': {'blocks': [], 'results': {}},
    }),
  ) as Data;
}

void main() {
  test('Nested presentation, mappings, existing tools and Python facts survive reversible binding', () {
    final old = source(sketch: true);
    const a = 'activities.py:create_activity', b = 'activities.py:activities';
    old['design'] = {
      'blocks': <Data>[
        {
          'kind': 'column',
          'id': 'frame',
          'children': <Data>[
            {'kind': 'heading', 'id': 'intro', 'text': 'Sketch heading'},
            {'kind': 'tool', 'id': 'list', 'target': b},
            {
              'kind': 'tool',
              'id': 'form',
              'target': a,
              'inputs': {
                'activity.title': {'label': 'Short title'},
              },
            },
          ],
        },
      ],
      'results': {
        b: {
          'narrow': {'kind': 'cards', 'title': 'title'},
          'wide': {'kind': 'table'},
        },
      },
      'forms': {
        a: {
          'clear_on_success': ['activity.title'],
        },
      },
    };
    final existing = source();
    existing['design']['blocks'].add({
      'kind': 'text',
      'id': 'footer',
      'text': 'Keep me',
    });
    existing['organization'] = {
      'hidden': [],
      'groups': {read: 'History'},
    };
    final original = jsonEncode(existing);
    final sketch = VisualDesign(old);
    sketch.style('activities.py', {
      'shared': {'accent': '#225599'},
    });
    final fresh = jsonEncode(sketch.draft);
    final match = RecordBinding(spec, existing, pair);
    final bound = match.bind(sketch, write, read);
    final request = bound.proposal();
    expect(request['op'], 'adaptive_layout');
    expect(request['visual_revision'], 'current');
    expect(request['organization'], existing['organization']);
    expect(request['appearance'][file]['shared']['accent'], '#225599');
    expect(bound.blocks.last['text'], 'Keep me');
    final children = bound.blocks.first['children'];
    expect(children[1]['target'], read);
    expect(children[2]['target'], write);
    expect(children[2]['inputs']['activity.title']['label'], 'Short title');
    expect(bound.design['results'][read], old['design']['results'][b]);
    expect(bound.design['forms'][write], old['design']['forms'][a]);
    expect(bound.writers(read), [write]);
    expect(jsonEncode(request), isNot(contains('activities.py')));
    bound.step(redo: false);
    expect(bound.dirty, isFalse);
    bound.step(redo: true);
    expect(bound.proposal(), request);
    expect(jsonEncode(sketch.draft), fresh);
    expect(jsonEncode(existing), original);
  });

  test(
    'Only exact, independently verified, visible unplaced record roles qualify',
    () {
      for (final change in <void Function(Data)>[
        (m) => m['tools'][write]['record']['name'] = 'Other',
        (m) => m['tools'][write]['record']['parameter'] = 'part',
        (m) => m['tools'][write]['fields'][0]['type'] = 'int',
        (m) => m['tools'][write]['fields'][0]['required'] = false,
        (m) => m['tools'][write]['fields'][0]['name'] = 'activity.other',
        (m) => m['tools'][read]['fields'].add({'name': 'other'}),
        (m) => m['results'][read]['page_size'] = 2,
        (m) => m['results'][read]['record'] = 'Other',
        (m) => m['results'][read]['fields'][1]['kind'] = 'date',
        (m) => m['results'][read]['output_only'] = [],
        (m) => m['results'][read]['columns'].add('other'),
        (m) => m['organization'] = {
          'hidden': [read],
          'groups': {},
        },
        (m) => m['design']['members'] = [read],
        (m) => m['design']['blocks'].add({
          'kind': 'tool',
          'id': 'other',
          'target': write,
        }),
      ]) {
        final m = source();
        change(m);
        final choices = RecordBinding(spec, m, pair);
        expect(choices.writers.isEmpty || choices.readers.isEmpty, isTrue);
        expect(
          () => choices.bind(VisualDesign(source(sketch: true)), write, read),
          throwsFormatException,
        );
      }
      expect(RecordBinding(spec, source(), {read}).writers, isEmpty);
    },
  );

  test('Refuse competing result mappings and retain the original source', () {
    final old = source(sketch: true);
    old['design']['results']['activities.py:activities'] = {
      'wide': {'kind': 'table'},
    };
    final target = source();
    target['design']['results'][read] = {
      'wide': {'kind': 'list'},
    };
    final before = jsonEncode(target);
    expect(
      () => RecordBinding(
        spec,
        target,
        pair,
      ).bind(VisualDesign(old), write, read),
      throwsFormatException,
    );
    expect(jsonEncode(target), before);
  });
  testWidgets(
    'Occupied sketch path connects explicitly, returns to draft and reviews only layout',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(1500, 1100);
      addTearDown(t.view.reset);
      final calls = <Data>[];
      final entries = <Data>[
        for (final (i, name) in ['post', 'recent'].indexed)
          {
            'file': file,
            'name': name,
            'target': i,
            'eligible': true,
            'surfaces': <String>[],
          },
      ];
      Data ok(Data data) => {'ok': true, 'result': data};
      await t.pumpWidget(
        Studio(
          request: (r) async {
            calls.add(r);
            switch (r['op']) {
              case 'project':
                return ok({'can_create': true, 'targets': <Data>[]});
              case 'sketch':
                return ok({'visual': source(sketch: true)});
              case 'rescan':
                return ok({
                  'can_create': true,
                  'targets': entries,
                  'adaptive': {'entries': entries, 'visual': source()},
                });
              case 'adaptive_layout':
                return r.containsKey('digest')
                    ? {'ok': false, 'error': 'Changed on disk'}
                    : ok({
                        'digest': 'only-layout',
                        'diff': '+ [visual."work.py"]',
                      });
              default:
                throw StateError(r.toString());
            }
          },
        ),
      );
      await t.pumpAndSettle();
      Future<void> tap(String label) async {
        final control = find.text(label).first;
        await t.ensureVisible(control);
        await t.pump(const Duration(milliseconds: 350));
        await t.tap(control);
        await t.pump();
        await t.pump(const Duration(milliseconds: 400));
        await t.pump(const Duration(milliseconds: 350));
      }

      await tap('Blank canvas');
      await tap('Add collection');
      final name = find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == 'Record name',
      );
      await t.enterText(name, 'Activity');
      await t.pump();
      await tap('Open canvas');
      await tap('Review changes');
      expect(find.text('Connect Activity'), findsOneWidget);
      expect(find.textContaining('passive list snapshot'), findsOneWidget);
      await tap('Cancel');
      await tap('Connect to existing module');
      await tap('Use these functions');
      await tap('Back to sketch');
      expect(find.text('Edit collection'), findsOneWidget);
      await tap('Connect to existing module');
      await tap('Use these functions');
      await tap('Review changes');
      expect(calls.last['op'], 'adaptive_layout');
      expect(calls.last['visual_revision'], 'current');
      expect(calls.last['scope'], file);
      expect(find.text('Review hug.layout.toml'), findsOneWidget);
      await tap('Save changes');
      expect(calls.last['digest'], 'only-layout');
      expect(find.text('Changed on disk'), findsOneWidget);
      expect(find.text('Back to sketch'), findsOneWidget);
      expect(calls.where((r) => r['op'] == 'sketch').single['mode'], 'preview');
      expect(calls.map((r) => r['op']).toSet(), {
        'project',
        'sketch',
        'rescan',
        'adaptive_layout',
      });
    },
  );
}
