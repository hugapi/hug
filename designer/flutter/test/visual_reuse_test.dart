import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_design.dart';
import 'package:hug_studio_flutter/visual_preview.dart';
import 'package:hug_studio_flutter/visual_sources.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show visualSource, create;

Data group({String id = 'definition'}) => {
  'id': id,
  'kind': 'card',
  'label': 'Location',
  'padding': 12,
  'max_width': 480,
  'style': {
    'shared': {'scale': 120},
  },
  'children': <Data>[
    {
      'id': 'inner',
      'kind': 'column',
      'children': <Data>[
        {'id': 'street', 'kind': 'heading', 'text': 'High Street'},
      ],
    },
  ],
};
Data use(String id) => {'id': id, 'kind': 'reuse', 'target': 'definition'};
Data design(List<Data> blocks) {
  final source = visualSource();
  source['design']['blocks'] = blocks;
  source['layout'] = 'stack';
  return source;
}

VisualPreview preview(WidgetTester t) =>
    t.widget(find.byType(VisualPreview, skipOffstage: false));
Finder item(int pane, String id) => find.byKey(ValueKey('select:$pane:$id'));
Future<void> click(WidgetTester t, Finder f) async {
  await t.ensureVisible(f);
  await t.pumpAndSettle();
  await t.tapAt(t.getCenter(f));
  await t.pumpAndSettle();
}

Future<void> show(
  WidgetTester t,
  List<Data> blocks, {
  double width = 1460,
}) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = Size(width, 950);
  addTearDown(t.view.reset);
  await t.pumpWidget(
    Studio(
      request: (request) async {
        expect(request, {'op': 'project'});
        return {
          'ok': true,
          'result': {
            'version': 1,
            'targets': <Data>[],
            'adaptive': {'visual': design(blocks)},
          },
        };
      },
    ),
  );
  await t.pumpAndSettle();
  await t.tap(find.text('Compare'));
  await t.pumpAndSettle();
}

void main() {
  test(
    'Local accent preserves responsive rules through edits, reset and detach',
    () {
      final origin = group()
        ..['style'] = {
          'shared': {'scale': 125, 'spacing': 18, 'accent': '#225E98'},
          'narrow': {'spacing': 8, 'accent': '#00766A'},
        };
      final copy = use('second')
        ..['style'] = {
          'shared': {'accent': '#6747A6'},
          'narrow': {'spacing': 4},
        };
      final m = VisualDesign(design([origin, copy, use('third')]));
      Data rendered(int index) =>
          VisualGroups(m.preview).display()[index]['style'];
      expect(rendered(1), {
        'shared': {'scale': 125, 'spacing': 18, 'accent': '#6747A6'},
        'narrow': {'spacing': 4, 'accent': '#00766A'},
      });
      expect(rendered(2), origin['style']);
      final changed = {
        'shared': {'scale': 150, 'spacing': 24, 'accent': '#225E98'},
        'narrow': {'spacing': 12, 'accent': '#00766A'},
      };
      m.update({...origin, 'style': changed});
      expect(rendered(1)['shared']['scale'], 150);
      expect(rendered(1)['narrow']['spacing'], 4);
      expect(rendered(2), changed);
      m.update({
        ...copy,
        'style': {'shared': copy['style']['shared']},
      });
      expect(rendered(1)['narrow']['spacing'], 12);
      final before = rendered(1);
      final detached = m.detach('second');
      expect(detached, isNotNull);
      m.update(origin);
      expect(rendered(1), before);
      expect(rendered(2), origin['style']);
      final saved = m.proposal()['visual']['blocks'][1];
      expect(saved['style'], before);
      expect(saved.containsKey('original'), isFalse);
      expect(saved.containsKey('target'), isFalse);
    },
  );

  test('A change to either side cannot introduce equally specific rules', () {
    final local = use('copy')
      ..['style'] = {
        'web': {'spacing': 4},
      };
    final origin = group()
      ..['style'] = {
        'narrow': {'spacing': 8},
      };
    for (final pair in [
      (group(), local, origin),
      (origin, use('copy'), local),
    ]) {
      final m = VisualDesign(design([pair.$1, pair.$2]));
      final before = jsonEncode(m.draft);
      m.update(pair.$3);
      expect(m.rejection, contains('tie'));
      expect(jsonEncode(m.draft), before);
    }
  });

  test('Trace keeps selector order across both owners and records equal declarations', () {
    final trace = traceSources(
      [
        {
          'scope': 'Copy',
          'original': {
            'scope': 'Original',
            'rules': {
              'shared': {'spacing': 18},
              'narrow': {'spacing': 8},
            },
          },
          'rules': {
            'shared': {'spacing': 18},
            'narrow': {'spacing': 12},
          },
        },
      ],
      {'narrow'},
    )['spacing']!;
    expect(trace.declarations.map((d) => (d.owner, d.value)), [
      ('Copy', 12),
      ('Original', 8),
      ('Copy', 18),
      ('Original', 18),
    ]);
  });

  test(
    'Forward links inherit updates but keep their local values sparse on disk',
    () {
      final m = VisualDesign(
        design([
          {
            ...use('second'),
            'padding': 4,
            'label': 'Branch',
            'style': {
              'shared': {'emphasis': 'bold'},
            },
          },
          group(),
        ]),
      );
      expect(m.preview.first.containsKey('children'), isFalse);
      final first = VisualGroups(m.preview).display().first;
      expect(first['kind'], 'card');
      expect(first['label'], 'Branch');
      expect(first['padding'], 4);
      expect(first['max_width'], 480);
      expect(first['style'], {
        'shared': {'scale': 120, 'emphasis': 'bold'},
      });
      expect(VisualDesign.flatten([first]).map((e) => e['id']), [
        'second',
        'second/inner',
        'second/street',
      ]);
      m.update({'id': 'street', 'kind': 'heading', 'text': 'Pine Street'});
      final rendered = VisualGroups(m.preview).display();
      expect(
        VisualDesign.flatten(rendered).where((b) => b['text'] == 'Pine Street'),
        hasLength(2),
      );
      expect(m.proposal()['visual']['blocks'][0], {
        ...use('second'),
        'padding': 4,
        'label': 'Branch',
        'style': {
          'shared': {'emphasis': 'bold'},
        },
      });
      expect(
        jsonEncode(m.proposal()['visual']),
        isNot(contains('second/street')),
      );
      final before = jsonEncode(m.draft);
      m.update({...m.preview.first, 'min_width': 512});
      expect(m.rejection, contains('width'));
      expect(jsonEncode(m.draft), before);
    },
  );

  test(
    'Detach gives every node a fresh ID and edits do not bleed across copies',
    () {
      final m = VisualDesign(design([group()]));
      final link = m.link('definition')!;
      final second = m.link('definition')!;
      final existing = VisualDesign.flatten(m.complete)
          .map((b) => b['id'])
          .toSet();
      final detached = m.detach(link)!;
      final instance = VisualDesign.flatten(m.preview)
          .firstWhere((b) => b['id'] == detached);
      final nodes = VisualDesign.flatten([instance]).toList();
      expect(nodes, hasLength(3));
      expect(nodes.map((b) => b['id']).where(existing.contains), isEmpty);
      expect(instance.containsKey('target'), isFalse);
      m.update({...nodes.last, 'text': 'Independent text'});
      final copies = VisualGroups(m.preview).display();
      expect(
        VisualDesign.flatten(copies).where((b) => b['text'] == 'High Street'),
        hasLength(2),
      );
      expect(
        VisualDesign.flatten(copies)
            .where((b) => b['text'] == 'Independent text'),
        hasLength(1),
      );
      expect(
        VisualGroups(m.complete).copies['definition']!.single['id'],
        second,
      );
      m.step(redo: false);
      m.step(redo: false);
      expect(VisualGroups(m.complete).copies['definition'], hasLength(2));
      m.step(redo: true);
      expect(VisualGroups(m.complete).nodes[detached], isNotNull);
    },
  );

  test('A hidden tool or a link anywhere in the subtree blocks reuse or moves into an original', () {
    final m = VisualDesign(
      design([
        group(),
        {
          'id': 'private',
          'kind': 'row',
          'children': <Data>[
            {'id': 'writer', 'kind': 'tool', 'target': create},
          ],
        },
      ]),
    );
    m.exclude(create);
    expect(m.link('private'), isNull);
    final copy = m.link('definition')!;
    final before = jsonEncode(m.draft);
    expect(m.canMove('private', 'inner'), isFalse);
    expect(m.canMove('writer', 'definition'), isFalse);
    expect(m.canMove(copy, 'inner'), isFalse);
    m.move('private', 0, parent: 'inner');
    m.move(copy, 0, parent: 'inner');
    m.remove(m.preview.first);
    expect(jsonEncode(m.draft), before);
    expect(m.rejection, contains('Detach'));
    expect(m.link(copy), isNull);
    m.detach(copy);
    expect(m.canMove('private', 'inner'), isTrue);
    m.remove(m.preview.first);
    expect(VisualGroups(m.complete).nodes.containsKey('definition'), isFalse);
  });

  test('New links beside a linked parent and internal duplication never create cycles', () {
    final m = VisualDesign(
      design([
        {
          'kind': 'row',
          'id': 'wrapper',
          'children': [group(), use('there')],
        },
      ]),
    );
    expect(m.link('wrapper'), isNull);
    final key = m.link('inner')!;
    final raw = VisualGroups(m.complete);
    expect(VisualDesign.children(raw.nodes['wrapper']!).map((b) => b['id']), [
      'definition',
      key,
      'there',
    ]);
    final id = m.insert('row', copy: m.preview.first, after: 'wrapper');
    final copied = VisualGroups(m.complete).nodes[id]!;
    final all = VisualGroups([copied]);
    expect(all.check(), isNull);
    expect(all.copies.containsKey('definition'), isFalse);
    expect(all.copies.keys.every(all.nodes.containsKey), isTrue);
  });

  test(
    'Expanded counts and depth are bounded and invalid projections stay inert',
    () {
      final m = VisualDesign(
        design([
          {
            'id': 'many',
            'kind': 'row',
            'children': [
              for (int n = 0; n < 256; n++) {'id': 'row_$n', 'kind': 'divider'},
            ],
          },
        ]),
      );
      expect(m.link('many'), isNull);
      expect(m.dirty, isFalse);
      expect(m.rejection, contains('512'));
      Data deep = use('tooDeep');
      for (int n = 0; n < 10; n++)
        deep = {
          'kind': 'column',
          'id': 'col_$n',
          'children': [deep],
        };
      final nested = VisualGroups([group(), deep]);
      expect(nested.check(), contains('12'));
      final invalid = VisualGroups([use('self')..['target'] = 'self']);
      expect(invalid.display().single['kind'], 'help');
    },
  );

  testWidgets(
    'Linked copies are one selectable layer with no nested edits or drop gaps',
    (t) async {
      await show(t, [group()]);
      await click(t, find.widgetWithText(ListTile, 'Location'));
      await click(t, find.text('Make linked copy'));
      final link = preview(t).selected!;
      expect(preview(t).blocks[1]['kind'], 'reuse');
      for (final pane in [0, 1]) {
        expect(item(pane, link), findsOneWidget);
        expect(item(pane, 'street'), findsOneWidget);
        expect(item(pane, '$link/street'), findsNothing);
        expect(find.byKey(ValueKey('gap:$pane:$link:0')), findsNothing);
      }
      expect(find.text('High Street'), findsNWidgets(5));
      await click(t, find.text('Edit original'));
      expect(preview(t).selected, 'definition');
      expect(
        t
            .widget<TextButton>(find.widgetWithText(TextButton, 'Ungroup'))
            .onPressed,
        isNull,
      );
      await click(t, item(0, 'street'));
      final text = find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == 'Heading text',
      );
      await t.enterText(text, 'Maple Street');
      await t.pumpAndSettle();
      expect(find.text('Maple Street'), findsAtLeastNWidgets(4));
      await click(t, find.text('1 linked copy'));
      await click(t, find.text(link).last);
      expect(preview(t).selected, link);
      await click(t, find.text('Detach copy'));
      expect(preview(t).blocks[1]['kind'], 'card');
      expect(preview(t).selected, isNot(link));
      await click(t, find.byTooltip('Undo'));
      expect(preview(t).blocks[1]['kind'], 'reuse');
    },
  );

  testWidgets(
    'Linked tab navigation never selects children or overwrites the original',
    (t) async {
      final tabs = <Data>[
        {
          'id': 'definition',
          'kind': 'tabs',
          'children': <Data>[
            {
              'id': 'first',
              'kind': 'text',
              'label': 'Details',
              'text': 'First section',
            },
            {
              'id': 'second',
              'kind': 'text',
              'label': 'More',
              'text': 'Additional section',
            },
          ],
        },
        use('tabsCopy'),
      ];
      await show(t, tabs);
      await click(
        t,
        find.descendant(of: item(0, 'tabsCopy'), matching: find.text('More')),
      );
      expect(preview(t).selected, 'tabsCopy');
      expect(
        find.descendant(
          of: item(0, 'tabsCopy'),
          matching: find.text('Additional section'),
        ),
        findsOneWidget,
      );
      expect(item(0, 'tabsCopy/second'), findsNothing);
      expect(
        find.descendant(
          of: item(0, 'definition'),
          matching: find.text('First section'),
        ),
        findsOneWidget,
      );
      expect(find.text('Reset content and views'), findsNothing);
    },
  );
  testWidgets(
    'Narrow Layers moves between a linked copy and its source without duplicate controls',
    (t) async {
      await show(t, [group(), use('east')], width: 390);
      await click(t, find.text('Layers').last);
      expect(find.widgetWithText(ListTile, 'High Street'), findsOneWidget);
      await click(t, find.widgetWithText(ListTile, 'Copy of definition'));
      await click(t, find.text('Edit original'));
      expect(preview(t).selected, 'definition');
      await click(t, find.text('1 linked copy'));
      await click(t, find.text('east').last);
      await click(t, find.text('Detach copy'));
      expect(preview(t).blocks[1]['kind'], 'card');
      expect(find.text('Edit original'), findsNothing);
    },
  );
}
