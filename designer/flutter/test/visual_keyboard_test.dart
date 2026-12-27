import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show create;
import 'visual_responsive_test.dart' show open, click, preview, intro;

Future<void> press(WidgetTester t, LogicalKeyboardKey key) async {
  await t.sendKeyEvent(key);
  await t.pumpAndSettle();
}

Future<void> activate(
  WidgetTester t,
  Finder target, {
  bool menu = false,
}) async {
  for (var i = 0; i < 60; i++) {
    if (Focus.of(t.element(target)).hasPrimaryFocus) {
      await press(t, LogicalKeyboardKey.enter);
      return;
    }
    await press(
      t,
      menu ? LogicalKeyboardKey.arrowDown : LogicalKeyboardKey.tab,
    );
  }
  fail('Unable to focus $target');
}

Finder item(String name) =>
    find.widgetWithText(PopupMenuItem<VoidCallback>, name);
Future<void> command(WidgetTester t, String name) async {
  await activate(t, find.text('Layer actions'));
  await activate(
    t,
    find.descendant(of: item(name), matching: find.text(name)),
    menu: true,
  );
}

const group = {
  'id': 'one',
  'kind': 'card',
  'label': 'First',
  'children': <Data>[],
};
const second = {
  'id': 'two',
  'kind': 'card',
  'label': 'Second',
  'children': <Data>[],
};

void main() {
  testWidgets(
    'Compact selection can move, nest, duplicate and remove using the keyboard',
    (t) async {
      await open(t, 390, [group, second]);
      await click(t, find.text('Layers').last);
      await activate(
        t,
        find.descendant(
          of: find.widgetWithText(ListTile, 'Second'),
          matching: find.text('Second'),
        ),
      );
      await command(t, 'Move up');
      expect(preview(t).blocks.first['id'], 'two');
      await command(t, 'Move down');
      expect(preview(t).blocks[1]['id'], 'two');
      await command(t, 'Nest in previous container');
      expect(preview(t).blocks.first['children'].single['id'], 'two');
      await command(t, 'Duplicate');
      expect(preview(t).blocks.first['children'], hasLength(2));
      await command(t, 'Remove container');
      expect(preview(t).blocks.first['children'].single['id'], 'two');
    },
  );

  testWidgets('Keep the original while a linked copy depends on it', (t) async {
    await open(t, 1450, [
      {
        ...group,
        'children': <Data>[intro],
      },
      {'id': 'other', 'kind': 'reuse', 'target': 'one'},
    ]);
    await click(t, find.widgetWithText(ListTile, 'First'));
    await activate(t, find.text('Layer actions'));
    expect(
      t
          .widget<PopupMenuItem<VoidCallback>>(
            item('Ungroup and keep children'),
          )
          .enabled,
      isFalse,
    );
    await press(t, LogicalKeyboardKey.escape);
    expect(preview(t).blocks[1]['target'], 'one');
    expect(find.text('1 linked copy'), findsOneWidget);
  });
  testWidgets(
    'An interactive group cannot be duplicated and ungroup preserves children',
    (t) async {
      await open(t, 1450, [
        {
          ...group,
          'children': <Data>[
            intro,
            {'id': 'tool', 'kind': 'tool', 'target': create},
          ],
        },
      ]);
      await click(t, find.widgetWithText(ListTile, 'First'));
      await activate(t, find.text('Layer actions'));
      expect(
        t.widget<PopupMenuItem<VoidCallback>>(item('Duplicate')).enabled,
        isFalse,
      );
      await activate(t, find.text('Ungroup and keep children'), menu: true);
      expect(preview(t).blocks.first['id'], 'intro');
      expect(preview(t).blocks[1]['target'], create);
    },
  );
}
