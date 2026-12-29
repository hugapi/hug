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
  for (final width in [390.0, 1450.0]) {
    testWidgets(
      'Selection path distinguishes sibling labels without changing the design at $width',
      (t) async {
        await open(t, width, [
          {
            ...group,
            'label': 'Book',
            'children': <Data>[
              {...second, 'id': 'west', 'label': 'Room'},
              {
                ...second,
                'id': 'east',
                'label': 'Room',
                'children': <Data>[intro],
              },
            ],
          },
        ]);
        if (width < 1120) await click(t, find.text('Layers').last);
        final tile = find.widgetWithText(ListTile, 'Intro');
        await t.ensureVisible(tile);
        Focus.of(
          t.element(find.descendant(of: tile, matching: find.text('Intro'))),
        ).requestFocus();
        await t.pumpAndSettle();
        await t.sendKeyDownEvent(LogicalKeyboardKey.altLeft);
        await t.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
        await press(t, LogicalKeyboardKey.keyP);
        await t.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
        await t.sendKeyUpEvent(LogicalKeyboardKey.altLeft);
        expect(find.text('card · east'), findsOneWidget);
        await press(t, LogicalKeyboardKey.escape);
        expect(
          find.text('activities.py › Book › Room › Intro'),
          findsOneWidget,
        );
        expect(find.text('Run from block intro'), findsOneWidget);
        await click(t, find.byTooltip('Selection path'));
        expect(find.text('card · east'), findsOneWidget);
        expect(find.text('card · west'), findsNothing);
        await click(t, find.text('2. Room'));
        expect(preview(t).selected, 'east');
        expect(find.text('Run from block east'), findsOneWidget);
        await click(t, find.byTooltip('Selection path'));
        await click(t, find.text('activities.py').last);
        expect(preview(t).selected, isNull);
        expect(find.text('Saved'), findsOneWidget);
        expect(find.textContaining('Run from block'), findsNothing);
        expect(t.takeException(), isNull);
      },
    );
  }

  for (final width in [390.0, 1450.0]) {
    testWidgets('Move a hidden heading directly into a tab column at $width', (
      t,
    ) async {
      await open(t, width, [
        {
          'id': 'book',
          'label': 'Book',
          'kind': 'tabs',
          'children': <Data>[
            {
              'id': 'west',
              'kind': 'column',
              'label': 'Room',
              'children': <Data>[],
            },
            {
              'id': 'east',
              'kind': 'column',
              'label': 'Room',
              'children': <Data>[
                {'id': 'old', 'kind': 'text', 'text': 'Existing'},
              ],
            },
          ],
        },
        {
          ...intro,
          'variants': {
            'narrow': {'visible': false},
          },
        },
      ]);
      if (width < 1120) await click(t, find.text('Layers').last);
      await click(t, find.widgetWithText(ListTile, 'Intro'));
      await click(t, find.byTooltip('Move layer'));
      expect(
        t
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Move here'),
            )
            .enabled,
        false,
      );
      await click(t, find.text('Top level').last);
      expect(find.text('1. Book'), findsNothing);
      await click(t, find.text('1. Book / 2. Room').last);
      await click(t, find.text('2. At end').last);
      await click(t, find.text('1. Before Existing').last);
      await click(t, find.text('Move here'));
      final east = preview(t).blocks.first['children'][1];
      expect(east['children'].first['variants']['narrow']['visible'], false);
      expect(east['children'].last['id'], 'old');
      expect(preview(t).selected, 'intro');
      await click(t, find.byTooltip('Undo'));
      expect(preview(t).blocks[1]['id'], 'intro');
      await click(t, find.byTooltip('Redo'));
      expect(
        preview(t).blocks.first['children'][1]['children'].first['id'],
        'intro',
      );
    });
  }

  testWidgets(
    'Nesting follows the focused layer one level at a time and keeps peer order',
    (t) async {
      await open(t, 1460, [
        {
          ...group,
          'children': <Data>[
            second,
            intro,
            {'id': 'late', 'kind': 'text', 'text': 'Later'},
          ],
        },
        {'id': 'end', 'kind': 'heading', 'text': 'End'},
      ]);
      final tile = find.widgetWithText(ListTile, 'Intro');
      await t.ensureVisible(tile);
      await t.pumpAndSettle();
      Focus.of(
        t.element(find.descendant(of: tile, matching: find.text('Intro'))),
      ).requestFocus();
      await t.pumpAndSettle();
      await t.sendKeyDownEvent(LogicalKeyboardKey.altLeft);
      await t.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
      await press(t, LogicalKeyboardKey.arrowRight);
      expect(
        preview(t).blocks.first['children'].first['children'].single['id'],
        'intro',
      );
      await press(t, LogicalKeyboardKey.arrowLeft);
      expect(preview(t).blocks.first['children'].map((b) => b['id']), [
        'two',
        'intro',
        'late',
      ]);
      await press(t, LogicalKeyboardKey.arrowLeft);
      expect(preview(t).blocks.take(3).map((b) => b['id']), [
        'one',
        'intro',
        'end',
      ]);
      await press(t, LogicalKeyboardKey.arrowLeft);
      expect(preview(t).blocks.take(3).map((b) => b['id']), [
        'one',
        'intro',
        'end',
      ]);
      await t.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
      await t.sendKeyUpEvent(LogicalKeyboardKey.altLeft);
      await t.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await press(t, LogicalKeyboardKey.keyZ);
      await t.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      expect(preview(t).blocks.first['children'][1]['id'], 'intro');
    },
  );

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
