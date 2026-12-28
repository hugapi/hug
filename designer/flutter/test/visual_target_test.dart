import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/appearance.dart';
import 'package:hug_studio_flutter/controls.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_preview.dart';
import 'package:hug_studio_flutter/visual_sources.dart';
import 'package:material_ui/material_ui.dart';

Finder target(int i) => find.byKey(ValueKey('select:$i:recent'));
BuildContext pane(WidgetTester t, int i) => t.element(target(i));
double spacing(WidgetTester t, int i) => HugAppearance.spacing(pane(t, i), -1);
HugRecords records(WidgetTester t, int i) =>
    t.widget(find.descendant(of: target(i), matching: find.byType(HugRecords)));

class Host {
  final changes = <String>[];
  String? selected = 'recent';
  final blocks = <Data>[
    {
      'id': 'outer',
      'kind': 'card',
      'label': 'Reading room',
      'style': {
        'web+wide+dark+macos': {'spacing': 41},
      },
      'children': <Data>[
        {
          'id': 'recent',
          'kind': 'tool',
          'target': 'library.py:books',
          'label': 'Book shelf',
          'style': {
            'native+narrow+android': {'spacing': 25},
          },
          'result': {
            'columns': ['title', 'author'],
            'rows': [
              ['Private data', 'Private name'],
            ],
          },
        },
      ],
    },
  ];
  Future<void> mount(WidgetTester t, {double width = 1080}) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = Size(width, 790);
    addTearDown(t.view.reset);
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: StatefulBuilder(
            builder: (_, redraw) => VisualPreview(
              blocks: blocks,
              layout: 'stack',
              layers: const [
                {
                  'scope': 'project',
                  'rules': {
                    'shared': {'spacing': 9, 'emphasis': 'bold'},
                    'native+windows': {'spacing': 14},
                  },
                },
                {
                  'scope': 'library.py',
                  'rules': {
                    'web+linux': {'spacing': 18},
                  },
                },
              ],
              selected: selected,
              onSelect: (value) => redraw(() {
                changes.add(value);
                selected = value;
              }),
              onMove: (id, gap) => changes.add('$id to $gap'),
            ),
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
    await t.tap(find.text('Compare'));
    await t.pumpAndSettle();
  }
}

Future<void> menu(WidgetTester t, int pane, String label, String value) async {
  await t.tap(find.byTooltip('Preview $pane $label'));
  await t.pumpAndSettle();
  final item = find.text(value).last;
  await t.ensureVisible(item);
  await t.tapAt(t.getCenter(item));
  await t.pumpAndSettle();
}

void main() {
  test('Linked results trace mappings by property without consulting rows', () {
    final traces = resultSources(
      {
        'view_source': 'app.py:recent',
        'rows': [
          ['Private'],
        ],
        'presentation': {
          'shared': {
            'kind': 'table',
            'fields': ['name', 'rate'],
            'decimals': {'rate': 2},
            'search': true,
          },
          'narrow': {'decimals': <String, dynamic>{}, 'search': false},
          'targets': {
            'narrow+web': {'kind': 'auto'},
          },
        },
      },
      {'narrow', 'web'},
    );
    expect(
      traces.keys,
      unorderedEquals(['kind', 'fields', 'decimals', 'search']),
    );
    expect(traces['kind']!.current.owner, 'app.py:recent');
    expect(traces['kind']!.current.rule, 'narrow+web');
    expect(traces['kind']!.inherited!.value, 'table');
    expect(
      sourceValue('fields', traces['fields']!.current.value),
      'name, rate',
    );
    expect(
      sourceValue('decimals', traces['decimals']!.current.value),
      'Original numbers',
    );
    expect(
      sourceValue('decimals', traces['decimals']!.inherited!.value),
      'rate (2)',
    );
    expect(sourceValue('search', traces['search']!.current.value), 'No');
  });

  testWidgets(
    'Repeated labels identify the exact winning and inherited layer',
    (t) async {
      final host = Host();
      final outer = host.blocks.single;
      final inner = outer['children'].first;
      for (final layer in [outer, inner]) {
        layer['label'] = 'Shelf';
        layer['style'] = {
          'shared': {'spacing': 21},
        };
      }
      await host.mount(t);
      await t.tap(find.byTooltip('Preview 1 style sources'));
      await t.pumpAndSettle();
      expect(find.text('Shelf (layer recent) · shared'), findsOneWidget);
      expect(
        find.text('Inherits 21 px from Shelf (layer outer) · shared'),
        findsOneWidget,
      );
      expect(
        find.bySemanticsLabel(RegExp(r'Shelf \(layer recent\)')),
        findsOneWidget,
      );
      expect(
        find.bySemanticsLabel(RegExp(r'Shelf \(layer outer\)')),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'Style history follows the active preview and leaves the draft alone',
    (t) async {
      final host = Host();
      host.blocks.single['style']['shared'] = <String, int>{'spacing': 21};
      await host.mount(t);
      expect(spacing(t, 0), 21);
      await t.tap(find.byTooltip('Preview 1 style sources'));
      await t.pumpAndSettle();
      expect(
        find.text('Inherits 18 px from library.py · web+linux'),
        findsOneWidget,
      );
      final earlier = find.text('9 px from project · shared');
      expect(earlier, findsNothing);
      final reveal = find.text('Show all 3 spacing sources');
      await t.ensureVisible(reveal);
      await t.tap(reveal);
      await t.pumpAndSettle();
      expect(earlier, findsOneWidget);
      expect(find.textContaining('native+windows'), findsNothing);
      expect(find.textContaining('Private data'), findsNothing);
      await t.tap(find.text('Hide earlier spacing sources'));
      await t.pumpAndSettle();
      expect(earlier, findsNothing);
      await t.tap(find.text('Close'));
      await t.pumpAndSettle();
      expect(host.changes, isEmpty);
    },
  );

  test('Equal values from different scopes remain distinct through reset', () {
    final layers = <Data>[
      for (final scope in [
        'project',
        'books',
        'books/lib.py',
        'books/lib.py:home',
        'Shelf',
        'Shelf',
      ])
        {
          'scope': scope,
          'rules': <String, dynamic>{
            'shared': <String, dynamic>{'scale': 110},
            'wide': <String, dynamic>{'scale': 130},
            'native+narrow': <String, dynamic>{'scale': 125},
          },
        },
    ];
    final axes = {'native', 'narrow'};
    final steps = traceSources(layers, axes)['scale']!.declarations;
    expect(steps.length, 12);
    for (final step in steps) {
      expect(resolveAppearance(layers, axes)['scale'], step.value);
      (layers[step.index]['rules'] as Data).remove(step.rule);
    }
    expect(resolveAppearance(layers, axes), isEmpty);
  });

  testWidgets(
    'Style sources reveal the next width without editing either pane',
    (t) async {
      final host = Host();
      final layer = host.blocks.single['children'].first as Data;
      layer.addAll({
        'min_width': 340,
        'max_width': 440,
        'variants': {
          'narrow': {
            'width': {'max': 310},
          },
          'native+narrow': {'width': 'auto'},
        },
      });
      await host.mount(t);
      await t.tap(find.byTooltip('Preview 2 style sources'));
      await t.pumpAndSettle();
      expect(find.text('Width · Automatic'), findsOneWidget);
      expect(find.text('recent · native+narrow'), findsOneWidget);
      expect(
        find.text('Inherits Up to 310 px from recent · narrow'),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.textContaining('Private'),
        ),
        findsNothing,
      );
      await t.tap(find.text('Close'));
      await t.pumpAndSettle();
      await menu(t, 2, 'renderer', 'Web');
      await t.tap(find.byTooltip('Preview 2 style sources'));
      await t.pumpAndSettle();
      expect(find.text('Width · Up to 310 px'), findsOneWidget);
      expect(
        find.text('Inherits 340 – 440 px from recent · shared'),
        findsOneWidget,
      );
      expect(host.changes, isEmpty);
    },
  );

  test(
    'Source trace distinguishes matching labels and excludes input values',
    () {
      final trace = traceSources(
        [
          for (final size in [10, 20])
            {
              'scope': 'Shelf',
              'rules': {
                'shared': {'spacing': size},
              },
            },
        ],
        {'narrow'},
      );
      expect(trace['spacing']!.current.value, 20);
      expect(trace['spacing']!.inherited!.value, 10);
      final input = placementSources(
        {
          'id': 'record',
          'inputs': {
            'name': {
              'narrow': {'label': 'Short'},
            },
          },
          'form': {
            'fields': [
              {'name': 'name', 'label': 'Full name', 'default': 'Private'},
            ],
          },
        },
        {'narrow'},
        field: 'name',
      );
      expect(input.keys, ['label']);
      expect(input['label']!.current.value, 'Short');
      expect(input['label']!.inherited!.value, 'Full name');
      expect(input.toString(), isNot(contains('Private')));
    },
  );

  testWidgets(
    'Renderer, platform, brightness and size resolve independently through the shared cascade',
    (t) async {
      final host = Host();
      await host.mount(t);
      expect(spacing(t, 0), 18);
      expect(spacing(t, 1), 9);
      await menu(t, 1, 'platform', 'Windows');
      expect(spacing(t, 0), 9);
      await menu(t, 1, 'renderer', 'Native');
      expect(spacing(t, 0), 14);
      expect(MediaQuery.sizeOf(pane(t, 0)).width, 840);
      await menu(t, 1, 'size', 'Android · 360 × 800');
      expect(spacing(t, 0), 14);
      expect(MediaQuery.sizeOf(pane(t, 0)).width, 360);
      await menu(t, 1, 'platform', 'Android');
      expect(spacing(t, 0), 25);
      expect(spacing(t, 1), 9);
      await menu(t, 2, 'platform', 'macOS');
      await menu(t, 2, 'renderer', 'Web');
      await menu(t, 2, 'display options', 'Dark appearance');
      expect(spacing(t, 1), 9);
      await menu(t, 2, 'size', 'Tablet · 820 × 1180');
      expect(spacing(t, 1), 41);
      expect(spacing(t, 0), 25);
      expect(Theme.of(pane(t, 0)).brightness, Brightness.light);
      expect(Theme.of(pane(t, 1)).brightness, Brightness.dark);
      await t.tap(find.byTooltip('Preview 2 style sources'));
      await t.pumpAndSettle();
      expect(find.text('Web · macOS · Dark'), findsOneWidget);
      expect(find.text('Selected layer · Book shelf'), findsOneWidget);
      expect(find.text('Spacing · 41 px'), findsOneWidget);
      expect(find.text('Inherits 9 px from project · shared'), findsOneWidget);
      expect(find.text('Reading room · web+wide+dark+macos'), findsOneWidget);
      expect(find.text('project · shared'), findsOneWidget);
      expect(find.textContaining('native+narrow+android'), findsNothing);
      await t.tap(find.text('Close'));
      await t.pumpAndSettle();
      expect(host.changes, isEmpty);
    },
  );

  testWidgets(
    'Changing targets preserves sample state, shared selection and independent denial scenes',
    (t) async {
      final host = Host();
      await host.mount(t, width: 650);
      await menu(t, 1, 'sample state', 'Single');
      expect(records(t, 0).rows, hasLength(1));
      expect(records(t, 1).rows, hasLength(4));
      await menu(t, 1, 'platform', 'iOS');
      await menu(t, 2, 'platform', 'Android');
      for (final state in [
        'Loading',
        'Invalid',
        'Denied',
        'Offline',
        'Failed',
      ]) {
        await menu(t, 2, 'sample state', state);
        expect(find.byType(HugRecords), findsOneWidget);
        expect(records(t, 0).rows, hasLength(1));
        expect(find.textContaining('Private'), findsNothing);
        expect(spacing(t, 1), 25);
      }
      await menu(t, 2, 'sample state', 'Empty');
      expect(records(t, 1).rows, isEmpty);
      expect(host.changes, isEmpty);
      await t.tapAt(t.getCenter(target(0)));
      await t.pumpAndSettle();
      expect(host.changes, ['recent']);
      expect(find.text('Morning walk'), findsOneWidget);
    },
  );

  testWidgets(
    'Narrow canvas switches panes without merging choices, and keyboard opens origin details',
    (t) async {
      final host = Host();
      await host.mount(t, width: 360);
      expect(MediaQuery.sizeOf(pane(t, 1)).width, 390);
      await t.tap(find.bySemanticsLabel('Show preview 1'));
      await t.pumpAndSettle();
      await menu(t, 1, 'platform', 'Windows');
      await menu(t, 1, 'renderer', 'Native');
      expect(spacing(t, 0), 14);
      await t.tap(find.bySemanticsLabel('Show preview 2'));
      await t.pumpAndSettle();
      expect(spacing(t, 1), 9);
      await menu(t, 2, 'platform', 'Android');
      expect(spacing(t, 1), 25);
      await t.tap(find.bySemanticsLabel('Show preview 1'));
      await t.pumpAndSettle();
      expect(spacing(t, 0), 14);
      for (int i = 0; i < 18; i++) {
        await t.sendKeyEvent(LogicalKeyboardKey.tab);
        await t.pump();
        if (FocusManager.instance.primaryFocus?.context
                ?.findAncestorWidgetOfExactType<IconButton>()
                ?.tooltip ==
            'Preview 1 style sources')
          break;
      }
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(find.text('Native · Windows · Light'), findsOneWidget);
      await t.sendKeyEvent(LogicalKeyboardKey.escape);
      await t.pumpAndSettle();
      expect(find.byType(AlertDialog), findsNothing);
      expect(host.changes, isEmpty);
    },
  );
}
