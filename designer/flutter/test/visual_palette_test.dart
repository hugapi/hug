import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/visual_inspector.dart';
import 'package:hug_studio_flutter/visual_palette.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_inspector_test.dart' show Draft, activity, click, tap, scroll;

Finder box(String name) => find.byWidgetPredicate(
  (w) => w is TextField && w.decoration?.labelText == name,
);

Future<void> value(WidgetTester t, String name, String text) async {
  await scroll(t, box(name));
  await t.enterText(box(name), text);
  await t.testTextInput.receiveAction(TextInputAction.done);
  await t.pumpAndSettle();
}

Future<void> press(WidgetTester t, LogicalKeyboardKey key) async {
  await t.sendKeyEvent(key);
  await t.pumpAndSettle();
}

void main() {
  testWidgets(
    'A stack can remove an old gap but never offers spacing between overlapping children',
    (t) async {
      final draft = Draft({
        'id': 'deck',
        'kind': 'stack',
        'gap': 32,
        'padding': 8,
      });
      await draft.show(t);
      await click(t, 'Size & spacing');
      expect(box('Gap'), findsNothing);
      await click(t, 'Remove unused stack gap');
      expect(draft.block, {'id': 'deck', 'kind': 'stack', 'padding': 8});
      expect(find.text('Remove unused stack gap'), findsNothing);
    },
  );
  testWidgets(
    'Open by keyboard, choose a paragraph or cancel without adding a tool',
    (t) async {
      final inserts = <String>[];
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(body: VisualPalette(onInsert: inserts.add)),
        ),
      );
      expect(find.bySemanticsLabel('Insert content'), findsOneWidget);
      await press(t, LogicalKeyboardKey.tab);
      await press(t, LogicalKeyboardKey.enter);
      expect(find.text('Heading'), findsOneWidget);
      expect(find.text('Tool'), findsNothing);
      await press(t, LogicalKeyboardKey.escape);
      expect(inserts, isEmpty);
      await press(t, LogicalKeyboardKey.enter);
      expect(Focus.of(t.element(find.text('Heading'))).hasPrimaryFocus, isTrue);
      await press(t, LogicalKeyboardKey.arrowDown);
      await press(t, LogicalKeyboardKey.enter);
      expect(inserts, ['text']);
      await t.tap(find.bySemanticsLabel('Insert content'));
      await t.pumpAndSettle();
      await t.ensureVisible(find.text('Tabs'));
      await t.pumpAndSettle();
      await t.tap(find.text('Tabs'));
      await t.pumpAndSettle();
      expect(inserts, ['text', 'tabs']);
    },
  );

  testWidgets(
    'A dragged component reaches the canvas once without also inserting at the selection',
    (t) async {
      final accepted = <String>[], inserted = <String>[];
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Row(
              children: [
                VisualPalette(onInsert: inserted.add),
                const Spacer(),
                DragTarget<String>(
                  onAcceptWithDetails: (details) => accepted.add(details.data),
                  builder: (context, _, _) => const SizedBox(
                    width: 120,
                    height: 120,
                    child: Center(child: Text('Drop here')),
                  ),
                ),
              ],
            ),
          ),
        ),
      );
      await t.tap(find.bySemanticsLabel('Insert content'));
      await t.pumpAndSettle();
      final drag = await t.startGesture(t.getCenter(find.text('Heading')));
      await drag.moveBy(const Offset(50, 0));
      await t.pumpAndSettle();
      await drag.moveTo(t.getCenter(find.text('Drop here')));
      await t.pump();
      await drag.up();
      await t.pumpAndSettle();
      expect(accepted, ['new:heading']);
      expect(inserted, isEmpty);
      expect(find.text('Heading'), findsNothing);
    },
  );

  testWidgets(
    'Row layout uses explicit property edits without dropping children or tab labels',
    (t) async {
      final items = [
        {'id': 'a', 'kind': 'heading', 'text': 'One'},
      ];
      final draft = Draft({'id': 'tabs1', 'kind': 'row', 'children': items});
      await draft.show(t);
      await t.enterText(box('Label (optional)'), 'Morning');
      await t.pumpAndSettle();
      expect(draft.block['label'], 'Morning');
      await click(t, 'Size & spacing');
      await value(t, 'Width', '240');
      expect(draft.block['min_width'], 240);
      expect(draft.block['max_width'], 240);
      await value(t, 'Height', '75');
      await value(t, 'Padding', '0');
      await value(t, 'Flex', '24');
      await value(t, 'Gap', '128');
      await click(t, 'Alignment');
      await tap(t, find.text('Center').last);
      expect(
        t
            .widget<CheckboxListTile>(
              find.widgetWithText(CheckboxListTile, 'Wrap items'),
            )
            .value,
        isTrue,
      );
      await click(t, 'Wrap items');
      expect(draft.block, {
        'id': 'tabs1',
        'label': 'Morning',
        'kind': 'row',
        'children': items,
        'align': 'center',
        'wrap': false,
        'padding': 0,
        'gap': 128,
        'flex': 24,
        'min_width': 240,
        'max_width': 240,
        'min_height': 75,
        'max_height': 75,
      });
      await click(t, 'Reset size & spacing');
      expect(draft.block, {
        'id': 'tabs1',
        'kind': 'row',
        'children': items,
        'label': 'Morning',
      });
      await click(t, 'Duplicate');
      await click(t, 'Ungroup');
      expect(draft.actions, ['duplicate', 'remove']);
    },
  );

  testWidgets(
    'Keyboard, focus loss and dragging apply bounded sizes in one edit per gesture',
    (t) async {
      final draft = Draft({'id': 'a', 'kind': 'spacer'});
      await draft.show(t);
      await click(t, 'Size & spacing');
      await t.enterText(box('Width'), '180');
      await press(t, LogicalKeyboardKey.tab);
      expect(draft.block['min_width'], 180);
      await tap(t, box('Width'));
      await press(t, LogicalKeyboardKey.arrowUp);
      expect(draft.block['min_width'], 181);
      expect(draft.block['max_width'], 181);
      final before = draft.edits.length;
      await t.drag(find.byTooltip('Drag to change width'), const Offset(52, 0));
      await t.pumpAndSettle();
      expect(draft.edits, hasLength(before + 1));
      expect(draft.block['min_width'], greaterThan(181));
      expect(draft.block['min_width'], draft.block['max_width']);
      await tap(t, find.byTooltip('Reset width'));
      expect(draft.block, {'id': 'a', 'kind': 'spacer'});
      await value(t, 'Padding', '129');
      expect(draft.block.containsKey('padding'), isFalse);
      await value(t, 'Flex', '0');
      expect(draft.block.containsKey('flex'), isFalse);
      await value(t, 'Width', '-1');
      expect(draft.block.containsKey('min_width'), isFalse);
      await click(t, 'Size limits');
      await value(t, 'Min width', '128');
      await value(t, 'Max width', '100');
      expect(draft.block.containsKey('max_width'), isFalse);
      await value(t, 'Max width', '4096');
      expect(draft.block['min_width'], 128);
      expect(draft.block['max_width'], 4096);
      await value(t, 'Max width', '4097');
      expect(draft.block['max_width'], 4096);
      expect(find.text('Wrap items'), findsNothing);
      expect(find.text('Alignment'), findsNothing);
    },
  );

  testWidgets(
    'A form keeps its target and result when resized. Label and help support text',
    (t) async {
      final original = activity();
      final draft = Draft(original);
      await draft.show(t);
      await click(t, 'Size & spacing');
      await value(t, 'Height', '90');
      expect(draft.block, {...original, 'min_height': 90, 'max_height': 90});
      expect(find.text('Duplicate'), findsNothing);
      for (final kind in ['label', 'help']) {
        draft.block = {'id': kind, 'kind': kind, 'text': 'Add a note'};
        await draft.show(t);
        await t.enterText(find.byType(TextField).first, 'Disabled until saved');
        await t.pumpAndSettle();
        expect(draft.block['text'], 'Disabled until saved');
      }
    },
  );

  testWidgets(
    'Pick a local icon, add or remove its label, and fit enlarged text',
    (t) async {
      final draft = Draft({'id': 'sig', 'kind': 'icon', 'icon': 'star'});
      await draft.show(t);
      await tap(t, find.text('Icon').last);
      await tap(t, find.text('check').last);
      expect(draft.block['icon'], 'check');
      await t.enterText(box('Label (optional)'), 'Done');
      await t.pumpAndSettle();
      expect(draft.block['label'], 'Done');
      await t.enterText(box('Label (optional)'), '');
      await t.pumpAndSettle();
      expect(draft.block.containsKey('label'), isFalse);
      draft.block = {'id': 'legend', 'kind': 'grid'};
      await draft.show(t, scale: 2);
      await click(t, 'Size & spacing');
      await click(t, 'Size limits');
      await scroll(t, box('Flex'));
      expect(find.text('Wrap items'), findsNothing);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'Existing tools disable duplicate and ungroup describes preservation',
    (t) async {
      final actions = <String>[];
      final block = {
        'id': 'panel',
        'kind': 'tabs',
        'children': [activity()],
      };
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: VisualInspector(
              block: block,
              onChange: (_) => fail('Unexpected mutation'),
              onEditFunction: null,
              onDuplicate: null,
              onRemove: () => actions.add('ungroup'),
            ),
          ),
        ),
      );
      await t.pumpAndSettle();
      expect(find.textContaining('Move tools outside'), findsOneWidget);
      await click(t, 'Duplicate');
      expect(actions, isEmpty);
      await click(t, 'Ungroup');
      expect(actions, ['ungroup']);
      final empty = Draft({'id': 'panel2', 'kind': 'tabs'});
      await empty.show(t);
      await click(t, 'Remove container');
      expect(empty.actions, ['remove']);
    },
  );

  testWidgets(
    'Limits count UTF-8 bytes and a fixed size applies once per edit',
    (t) async {
      final draft = Draft({'kind': 'card', 'id': 'one'});
      await draft.show(t);
      await t.enterText(box('Label (optional)'), 'é' * 129);
      await t.pumpAndSettle();
      expect(find.text('Limit this to 256 UTF-8 bytes.'), findsOneWidget);
      await t.enterText(box('Label (optional)'), 'é' * 128);
      await t.pumpAndSettle();
      expect(find.text('Limit this to 256 UTF-8 bytes.'), findsNothing);
      await click(t, 'Size & spacing');
      final before = draft.edits.length;
      await value(t, 'Height', '100');
      expect(draft.edits.length, before + 1);
    },
  );
}
