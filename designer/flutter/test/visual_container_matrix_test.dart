import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_design.dart';
import 'package:hug_studio_flutter/visual_palette.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_keyboard_test.dart' show activate, command, item, press;
import 'visual_responsive_test.dart' show open, click, preview, intro;

Finder layer(String id) => find.byKey(ValueKey('layer:$id'));

Future<void> focusLayer(WidgetTester t, String id) async {
  final title = find
      .descendant(of: layer(id), matching: find.byType(Text))
      .first;
  for (var i = 0; i < 80; i++) {
    if (Focus.of(t.element(title)).hasPrimaryFocus) return;
    await press(t, LogicalKeyboardKey.tab);
  }
  fail('Cannot reach $id by Tab');
}

Future<void> shortcut(
  WidgetTester t,
  LogicalKeyboardKey key, {
  bool indent = false,
}) async {
  final modifier = key == LogicalKeyboardKey.keyZ
      ? LogicalKeyboardKey.controlLeft
      : LogicalKeyboardKey.altLeft;
  await t.sendKeyDownEvent(modifier);
  if (indent) await t.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
  await press(t, key);
  if (indent) await t.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
  await t.sendKeyUpEvent(modifier);
}

Future<void> drag(WidgetTester t, Finder from, String destination) async {
  final gesture = await t.startGesture(t.getCenter(from));
  await gesture.moveBy(const Offset(48, 0));
  await t.pumpAndSettle();
  await gesture.moveTo(
    t.getCenter(find.byKey(ValueKey('layer-drop:$destination'))),
  );
  await t.pump();
  await gesture.up();
  await t.pumpAndSettle();
}

Finder handle(String id) =>
    find.descendant(of: layer(id), matching: find.byType(Draggable<String>));

void main() {
  for (final kind in VisualDesign.containers) {
    for (final keys in [true, false]) {
      testWidgets(
        '$kind composition and undo by ${keys ? "keyboard" : "pointer"}',
        (t) async {
          await open(t, 1460, [
            intro,
            {'id': 'next', 'kind': 'text', 'text': 'Bring tools'},
            {'id': 'tail', 'kind': 'divider'},
          ]);
          List<Data> blocks() => preview(t).blocks;
          final initial = blocks();
          if (keys) {
            await activate(t, find.text('Insert content'));
            await activate(
              t,
              find.descendant(
                of: find.byType(MenuItemButton),
                matching: find.text(visualItems[kind]!.$1),
              ),
              menu: true,
            );
          } else {
            await click(t, find.bySemanticsLabel('Insert content'));
            await drag(
              t,
              find.widgetWithText(MenuItemButton, visualItems[kind]!.$1),
              'before:intro',
            );
          }
          final inserted = blocks();
          expect(
            inserted.first['kind'],
            kind,
            reason: inserted.map((b) => b['id']).join(','),
          );
          expect(inserted.skip(1), initial);
          final String id = inserted.first['id'];
          final undo = [initial, inserted];
          for (final child in ['intro', 'next']) {
            if (keys) {
              await focusLayer(t, child);
              await shortcut(t, LogicalKeyboardKey.arrowRight, indent: true);
            } else {
              await drag(t, handle(child), 'inside:$id');
            }
            expect(preview(t).selected, child);
            undo.add(blocks());
          }
          final nested = blocks();
          expect(nested.first['children'], initial.take(2));
          if (keys) {
            await shortcut(t, LogicalKeyboardKey.arrowUp);
            await focusLayer(t, id);
            await press(t, LogicalKeyboardKey.enter);
          } else {
            await drag(t, handle('next'), 'before:intro');
            await click(
              t,
              find.descendant(of: layer(id), matching: find.byType(ListTile)),
            );
          }
          final reordered = blocks();
          final children = [initial[1], initial[0]];
          expect(reordered.first['children'], children);
          expect(reordered.skip(1), initial.skip(2));
          Future<void> action(String name) async {
            if (keys) return command(t, name);
            await click(t, find.text('Layer actions'));
            await click(t, item(name));
          }

          await action('Duplicate');
          final duplicated = blocks();
          expect(duplicated.first, reordered.first);
          expect(duplicated[1]['kind'], kind);
          expect(duplicated.skip(2), initial.skip(2));
          final copies = VisualDesign.children(duplicated[1]);
          expect(copies.map((b) => b['text']), children.map((b) => b['text']));
          final ids = VisualDesign.flatten(duplicated).map((b) => b['id']);
          expect(ids.toSet().length, ids.length);
          await action('Ungroup and keep children');
          expect(blocks(), [reordered.first, ...copies, ...initial.skip(2)]);
          undo.addAll([reordered, duplicated]);
          for (final expected in undo.reversed) {
            if (keys) {
              await shortcut(t, LogicalKeyboardKey.keyZ);
            } else {
              await click(t, find.byTooltip('Undo'));
            }
            expect(blocks(), expected);
          }
          // Reapply just the empty container. Removing it must leave all
          // former children untouched and the same identity recoverable.
          if (keys) {
            await shortcut(t, LogicalKeyboardKey.keyZ, indent: true);
            await focusLayer(t, id);
            await t.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
            await press(t, LogicalKeyboardKey.f10);
            await t.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
          } else {
            await click(t, find.byTooltip('Redo'));
            await click(
              t,
              find.descendant(of: layer(id), matching: find.byType(ListTile)),
            );
          }
          expect(blocks(), inserted);
          if (keys) {
            await activate(
              t,
              find.descendant(
                of: item('Remove container'),
                matching: find.text('Remove container'),
              ),
              menu: true,
            );
          } else {
            await action('Remove container');
          }
          expect(blocks(), initial);
          if (keys) {
            await shortcut(t, LogicalKeyboardKey.keyZ);
          } else {
            await click(t, find.byTooltip('Undo'));
          }
          expect(blocks(), inserted);
        },
      );
    }
  }
}
