import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_preview.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show result, visualSource;

Future<void> open(
  WidgetTester t,
  double width,
  List<Data> blocks, {
  Data? presentation,
}) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = Size(width, 940);
  addTearDown(t.view.reset);
  final source = visualSource()
    ..['layout'] = 'single'
    ..['appearance'] = <Data>[
      {'scope': 'project', 'rules': <String, dynamic>{}},
      {'scope': 'activities.py', 'rules': <String, dynamic>{}},
    ];
  source['design']['blocks'] = blocks;
  if (presentation != null) source['design']['results'][result] = presentation;
  await t.pumpWidget(
    Studio(
      request: (request) async {
        expect(request['op'], 'project');
        return {
          'ok': true,
          'result': {
            'version': 1,
            'targets': <Data>[],
            'adaptive': {'visual': source},
          },
        };
      },
    ),
  );
  await t.pumpAndSettle();
  await t.tap(find.text('Compare'));
  await t.pumpAndSettle();
}

VisualPreview preview(WidgetTester t) =>
    t.widget<VisualPreview>(find.byType(VisualPreview, skipOffstage: false));

Future<void> click(WidgetTester t, Finder finder) async {
  await t.ensureVisible(finder);
  await t.pumpAndSettle();
  await t.tapAt(t.getCenter(finder));
  await t.pumpAndSettle();
}

const intro = {'id': 'intro', 'kind': 'heading', 'text': 'Intro'};

void main() {
  testWidgets(
    'Editing from a pane scopes only explicit changes, undo preserves the other width',
    (t) async {
      await open(t, 1460, [
        {'id': 'reader', 'kind': 'tool', 'target': result},
      ]);
      Data rules() =>
          preview(t).blocks.first['result']['presentation'] ??
          <String, dynamic>{};
      await click(t, find.byKey(const ValueKey('select:0:reader')));
      expect(
        find.text('Applies to both widths unless overridden.'),
        findsOneWidget,
      );
      await click(t, find.text('Edit Wide result'));
      expect(rules(), isEmpty);
      await click(t, find.text('Table'));
      expect(find.text('Table · Wide'), findsOneWidget);
      await click(t, find.byKey(const ValueKey('select:1:reader')));
      expect(find.text('Editing Wide'), findsOneWidget);
      await click(t, find.text('Edit Narrow result'));
      expect(find.text('Under 600 px'), findsOneWidget);
      await click(t, find.text('Cards'));
      expect(find.text('Cards · Narrow'), findsOneWidget);
      expect(rules()['narrow']['kind'], 'cards');
      expect(rules()['wide']['kind'], 'table');
      await click(t, find.byTooltip('Undo'));
      expect(rules().keys, ['wide']);
      expect(find.text('Table · Wide'), findsOneWidget);
      expect(find.text('Editing Narrow'), findsOneWidget);
      await click(t, find.byTooltip('Redo'));
      expect(find.text('Cards · Narrow'), findsOneWidget);
    },
  );

  testWidgets(
    'Pane shows the winning display even when editing a broader width',
    (t) async {
      await open(
        t,
        1460,
        [
          {'id': 'reader', 'kind': 'tool', 'target': result},
        ],
        presentation: <String, dynamic>{
          'shared': {'kind': 'table'},
          'targets': {
            'narrow+ios': {'kind': 'cards'},
          },
        },
      );
      await click(t, find.byKey(const ValueKey('select:1:reader')));
      expect(find.text('Table · Shared'), findsOneWidget);
      expect(find.text('Cards · Narrow + iOS'), findsOneWidget);
      await click(t, find.text('Edit Narrow result'));
      await click(t, find.text('List'));
      expect(
        preview(t).blocks.first['result']['presentation']['narrow']['kind'],
        'list',
      );
      expect(find.text('Cards · Narrow + iOS'), findsOneWidget);
      expect(find.text('Editing Narrow'), findsOneWidget);
      await click(t, find.byTooltip('Preview 2 style sources'));
      expect(find.text('Result view · Cards'), findsOneWidget);
      expect(find.text('This result · narrow+ios'), findsOneWidget);
      expect(
        find.text('Inherits List from This result · narrow'),
        findsOneWidget,
      );
      await click(t, find.text('Show all 3 result view sources'));
      expect(find.text('Table from This result · shared'), findsOneWidget);
      await click(t, find.text('Close'));
      expect(find.text('Editing Narrow'), findsOneWidget);
      await click(t, find.text('Wide'));
      expect(find.text('Editing Wide'), findsOneWidget);
      expect(find.text('Edit Narrow result'), findsOneWidget);
    },
  );

  testWidgets(
    'Layer reorder follows focus across repeated moves and stays inside its group',
    (t) async {
      await open(t, 1460, [
        {
          'id': 'panel',
          'kind': 'card',
          'label': 'Details',
          'children': <Data>[
            intro,
            {'id': 'second', 'kind': 'text', 'text': 'Detail'},
            {'id': 'third', 'kind': 'text', 'text': 'End'},
          ],
        },
        {'id': 'after', 'kind': 'heading', 'text': 'After'},
      ]);
      final introTile = find.widgetWithText(ListTile, 'Intro');
      await t.ensureVisible(introTile);
      await t.pumpAndSettle();
      Focus.of(
        t.element(find.descendant(of: introTile, matching: find.text('Intro'))),
      ).requestFocus();
      await t.pumpAndSettle();
      await t.sendKeyDownEvent(LogicalKeyboardKey.altLeft);
      for (final (step, expected) in [1, 2, 2, 1].indexed) {
        await t.sendKeyEvent(
          step == 3 ? LogicalKeyboardKey.arrowUp : LogicalKeyboardKey.arrowDown,
        );
        await t.pumpAndSettle();
        final blocks = preview(t).blocks;
        expect(blocks.first['children'][expected]['id'], 'intro');
        expect(blocks[1]['id'], 'after');
      }
      await t.sendKeyUpEvent(LogicalKeyboardKey.altLeft);
    },
  );
  testWidgets(
    'Insert, field and target guidance stay visible alongside application style scopes',
    (t) async {
      await open(t, 1280, []);
      expect(find.text('Insert content'), findsOneWidget);
      expect(find.textContaining('Select a field to edit it.'), findsOneWidget);
      expect(
        find.textContaining('open Style and choose Target filters'),
        findsOneWidget,
      );
      expect(find.text('project · All platforms'), findsOneWidget);
      expect(find.text('activities.py · All platforms'), findsOneWidget);
      await click(t, find.widgetWithText(ListTile, 'Create activity'));
      expect(find.text('Run app'), findsOneWidget);
      for (final kind in ['tool', 'action']) {
        final command = find.text('Run from $kind create_activity');
        expect(command, findsOneWidget);
        expect(t.getRect(command).right, lessThanOrEqualTo(1280));
      }
      expect(find.text('Review changes'), findsOneWidget);
      await click(t, find.text('Insert content'));
      expect(find.text('Card'), findsOneWidget);
      await t.sendKeyEvent(LogicalKeyboardKey.escape);
      await t.pumpAndSettle();
      expect(find.text('Card'), findsNothing);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'Breakpoint changes retain both simulated state and narrow edit scope',
    (t) async {
      await open(t, 1460, [
        {'id': 'reader', 'kind': 'tool', 'target': result},
      ]);
      await click(t, find.byTooltip('Preview 2 sample state'));
      await click(t, find.text('Empty').last);
      await click(t, find.widgetWithText(ListTile, 'Activities').first);
      await click(t, find.text('Narrow'));
      expect(find.textContaining('Under 600 px'), findsOneWidget);
      t.view.physicalSize = const Size(1050, 940);
      await t.pumpAndSettle();
      expect(find.byType(VisualPreview), findsOneWidget);
      expect(find.textContaining('· Empty'), findsOneWidget);
      t.view.physicalSize = const Size(1450, 940);
      await t.pumpAndSettle();
      expect(find.textContaining('Under 600 px'), findsOneWidget);
      await click(t, find.text('Cards'));
      final reader = preview(t).blocks.firstWhere((b) => b['target'] == result);
      expect(reader['result']['presentation'].keys, ['narrow']);
      expect(reader['result']['presentation']['narrow']['kind'], 'cards');
    },
  );

  testWidgets(
    'Sizing starts at the selected pane logical size and undoes once',
    (t) async {
      await open(t, 1460, [intro]);
      await click(t, find.byKey(const ValueKey('select:1:intro')));
      await click(t, find.text('Size & spacing'));
      final width = t
          .state<VisualPreviewState>(find.byType(VisualPreview))
          .selectedSize!
          .width;
      expect(width, inInclusiveRange(300, 390));
      final handle = find.byTooltip('Drag to change width');
      await t.ensureVisible(handle);
      await t.pumpAndSettle();
      await t.drag(handle, const Offset(52, 0));
      await t.pumpAndSettle();
      final block = preview(t).blocks.first;
      expect(block['min_width'], inInclusiveRange(width + 1, width + 52));
      expect(block['max_width'], block['min_width']);
      await click(t, find.byTooltip('Undo'));
      expect(preview(t).blocks.first.containsKey('min_width'), isFalse);
      await click(t, find.text('Size & spacing'));
      await click(
        t,
        find.byWidgetPredicate(
          (w) => w is TextField && w.decoration?.labelText == 'Width',
        ),
      );
      await t.sendKeyEvent(LogicalKeyboardKey.arrowUp);
      await t.pumpAndSettle();
      expect(preview(t).blocks.first['min_width'], width.round() + 1);
    },
  );

  testWidgets('Compact Layers supports parent drops and keyboard Add inside', (
    t,
  ) async {
    await open(t, 390, [
      intro,
      {'id': 'panel', 'kind': 'card', 'label': 'Details', 'children': <Data>[]},
    ]);
    await click(t, find.text('Layers').last);
    final handle = find.descendant(
      of: find.widgetWithText(ListTile, 'Intro'),
      matching: find.byType(Draggable<String>),
    );
    // A drop back on the adjacent gap must not fall through to the parent.
    final same = await t.startGesture(t.getCenter(handle));
    await same.moveBy(const Offset(20, 30));
    await t.pump();
    await same.moveTo(
      t.getCenter(find.byKey(const ValueKey('layer-drop:before:panel'))),
    );
    await t.pump();
    await same.up();
    await t.pumpAndSettle();
    expect(preview(t).blocks.first['id'], 'intro');
    final drag = await t.startGesture(t.getCenter(handle));
    await drag.moveBy(const Offset(20, 30));
    await t.pump();
    await drag.moveTo(
      t.getCenter(find.byKey(const ValueKey('layer-drop:inside:panel'))),
    );
    await t.pump();
    expect(find.text('Add inside'), findsOneWidget);
    await drag.up();
    await t.pumpAndSettle();
    expect(preview(t).blocks.first['children'].single['id'], 'intro');
    await click(t, find.byTooltip('Add inside Details'));
    await t.sendKeyEvent(LogicalKeyboardKey.arrowDown);
    await t.pumpAndSettle();
    await t.sendKeyEvent(LogicalKeyboardKey.enter);
    await t.pumpAndSettle();
    final children = preview(t).blocks.first['children'];
    expect(children, hasLength(2));
    expect(children.first['id'], 'intro');
    expect(children.last['id'], preview(t).selected);
  });

  testWidgets(
    'A palette edge drop inserts a peer and tool drops cannot enter a stack',
    (t) async {
      await open(t, 1460, [
        {
          'id': 'decor',
          'kind': 'stack',
          'label': 'Overlay',
          'children': <Data>[],
        },
        intro,
      ]);
      await click(t, find.bySemanticsLabel('Insert content'));
      final drag = await t.startGesture(t.getCenter(find.text('Heading')));
      await drag.moveBy(const Offset(50, 0));
      await t.pumpAndSettle();
      await drag.moveTo(
        t.getCenter(find.byKey(const ValueKey('layer-drop:after:decor'))),
      );
      await t.pump();
      expect(find.text('Insert after'), findsOneWidget);
      await drag.up();
      await t.pumpAndSettle();
      final ordered = preview(t).blocks.map((e) => e['id']).toList();
      expect(ordered.take(3), ['decor', preview(t).selected, 'intro']);
      expect(preview(t).blocks.first['children'], isEmpty);

      final handle = find.descendant(
        of: find.widgetWithText(ListTile, 'Activities'),
        matching: find.byType(Draggable<String>),
      );
      final move = await t.startGesture(t.getCenter(handle));
      await move.moveBy(const Offset(24, -30));
      await t.pump();
      await move.moveTo(
        t.getCenter(find.byKey(const ValueKey('layer-drop:inside:decor'))),
      );
      await t.pump();
      expect(find.text('Add inside'), findsNothing);
      await move.up();
      await t.pumpAndSettle();
      expect(preview(t).blocks.map((e) => e['id']), ordered);
    },
  );
}
