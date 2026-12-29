import 'dart:ui' show Tristate;

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/controls.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_block.dart';
import 'package:hug_studio_flutter/visual_preview.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_container_matrix_test.dart' show focusLayer, shortcut, layer;
import 'visual_keyboard_test.dart' show press;
import 'visual_reuse_test.dart' show click, item, preview, show, use;

Data notes() => {
  'id': 'definition',
  'kind': 'group',
  'label': 'Workshop',
  'children': <Data>[
    {'id': 'tag', 'kind': 'label', 'text': 'Supply list'},
    {'id': 'note', 'kind': 'help', 'text': 'Keep the aisle clear.'},
    {'id': 'star', 'kind': 'icon', 'icon': 'star'},
    {'id': 'alert', 'kind': 'icon', 'icon': 'warning', 'label': 'Check tools'},
    {'id': 'edge', 'kind': 'divider', 'label': 'End of notes'},
    {
      'id': 'gap',
      'kind': 'spacer',
      'label': 'Before details',
      'min_height': 32,
    },
  ],
};

Future<void> option(WidgetTester t, String value) async {
  await click(t, find.byTooltip('Preview 2 display options'));
  await click(t, find.text(value).last);
}

void main() {
  testWidgets(
    'Layers use preview names and announce position after keyboard moves',
    (t) async {
      await show(t, [notes()]);
      for (final pair in {
        'star': 'Star icon',
        'alert': 'Check tools',
        'gap': 'Before details',
      }.entries) {
        expect(
          find.descendant(of: layer(pair.key), matching: find.text(pair.value)),
          findsOneWidget,
        );
        expect(t.getSemantics(item(0, pair.key)).label, 'Select ${pair.value}');
      }
      expect(
        t
            .getSemantics(
              find.descendant(
                of: layer('star'),
                matching: find.text('Star icon'),
              ),
            )
            .label,
        'Star icon',
      );
      expect(
        t
            .getSemantics(
              find.descendant(
                of: layer('alert'),
                matching: find.text('Check tools'),
              ),
            )
            .label,
        contains('Check tools\nicon'),
      );
      await focusLayer(t, 'star');
      await shortcut(t, LogicalKeyboardKey.arrowUp);
      expect(preview(t).selected, 'star');
      final status = t.getSemantics(find.text('Draft'));
      expect(status.label, 'Draft. Workshop, position 2 of 6');
      expect(status.getSemanticsData().flagsCollection.isLiveRegion, isTrue);
      await shortcut(t, LogicalKeyboardKey.arrowDown);
      expect(
        t.getSemantics(find.text('Saved')).label,
        'Saved. Workshop, position 3 of 6',
      );
      await shortcut(t, LogicalKeyboardKey.arrowLeft, indent: true);
      expect(
        t.getSemantics(find.text('Draft')).label,
        'Draft. Top level, position 2 of 5',
      );
      expect(find.text('activities.py › Star icon'), findsOneWidget);
    },
  );
  testWidgets(
    'Editor names include the chosen symbol and spacer label, while decorative icons remain silent',
    (t) async {
      await show(t, [
        notes(),
        {...use('copy'), 'label': 'Library'},
      ]);
      for (final pane in [0, 1]) {
        for (final entry in {
          'definition': 'Workshop',
          'tag': 'Supply list',
          'note': 'Keep the aisle clear.',
          'star': 'Star icon',
          'alert': 'Check tools',
          'edge': 'End of notes',
          'gap': 'Before details',
          'copy': 'Library',
        }.entries) {
          final key = item(pane, entry.key);
          await t.ensureVisible(key);
          await t.pumpAndSettle();
          final node = t.getSemantics(key);
          expect(node.label, 'Select ${entry.value}');
          expect(node.getSemanticsData().flagsCollection.isButton, isTrue);
        }
        expect(item(pane, 'copy/tag'), findsNothing);
      }
      final icons = t.widgetList<Icon>(
        find.descendant(
          of: find.byType(VisualPreview),
          matching: find.byType(Icon),
        ),
      );
      expect(
        icons.where((i) => i.icon == Icons.star).map((i) => i.semanticLabel),
        [null, null, null, null],
      );
      expect(
        icons
            .where((i) => i.icon == Icons.warning_amber)
            .map((i) => i.semanticLabel),
        List.filled(4, 'Check tools'),
      );
      expect(find.text('Saved'), findsOneWidget);
    },
  );

  testWidgets(
    'Empty or whitespace drafts keep selection names until the next keystroke',
    (t) async {
      await show(t, [
        {'id': 'tag', 'kind': 'label', 'text': 'Temporary'},
        {'id': 'gap', 'kind': 'spacer'},
      ]);
      await click(t, item(0, 'tag'));
      Finder input(String text) => find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == text,
      );
      for (final value in ['', '   ', 'Corrected']) {
        await t.enterText(input('Label text'), value);
        await t.pumpAndSettle();
        for (final pane in [0, 1]) {
          final node = t.getSemantics(item(pane, 'tag'));
          expect(
            node.label,
            value.trim().isEmpty ? 'Select Label' : 'Select Corrected',
          );
          expect(
            node.getSemanticsData().flagsCollection.isSelected,
            Tristate.isTrue,
          );
        }
        expect(preview(t).selected, 'tag');
        expect(t.getSemantics(item(0, 'gap')).label, 'Select Spacer');
      }
    },
  );

  testWidgets(
    'Keyboard follows decorative children and a single linked placement at enlarged text and actual size',
    (t) async {
      await show(t, [
        notes(),
        {...use('copy'), 'label': 'Library'},
      ]);
      await option(t, 'Enlarged text');
      await option(t, 'Actual size');
      expect(MediaQuery.textScalerOf(t.element(item(1, 'tag'))).scale(10), 16);
      expect(MediaQuery.textScalerOf(t.element(item(0, 'tag'))).scale(10), 10);
      final order = <String>[];
      for (var i = 0; i < 90 && order.length < 8; i++) {
        await press(t, LogicalKeyboardKey.tab);
        final focus = FocusManager.instance.primaryFocus?.context;
        if (focus == null) continue;
        final slot = focus.findAncestorWidgetOfExactType<VisualPreview>();
        if (slot == null) continue;
        String? id;
        focus.visitAncestorElements((element) {
          final key = element.widget.key;
          if (key is ValueKey<String> && key.value.startsWith('select:1:')) {
            id = key.value.split(':').last;
            return false;
          }
          return true;
        });
        if (id == null || order.lastOrNull == id) continue;
        await press(t, LogicalKeyboardKey.enter);
        expect(preview(t).selected, id);
        order.add(id!);
      }
      expect(order, [
        'definition',
        'tag',
        'note',
        'star',
        'alert',
        'edge',
        'gap',
        'copy',
      ]);
      expect(find.text('Saved'), findsOneWidget);
      expect(find.byType(HugForm), findsWidgets);
      expect(
        t.widgetList<HugForm>(find.byType(HugForm)).every((form) => form.inert),
        isTrue,
      );
    },
  );

  testWidgets(
    'Target names and visibility follow the pane in an offline simulation',
    (t) async {
      await show(t, [
        {
          'id': 'mark',
          'kind': 'icon',
          'icon': 'info',
          'variants': {
            'narrow': {'icon': 'event', 'label': 'Workshop date'},
          },
        },
        {
          'id': 'hint',
          'kind': 'help',
          'text': 'Bring a notebook',
          'variants': {
            'narrow': {'visible': false},
          },
        },
      ]);
      await click(t, find.byTooltip('Preview 2 sample state'));
      await click(t, find.text('Offline').last);
      expect(
        find.text('Offline. Reconnect before trying again.'),
        findsWidgets,
      );
      expect(t.getSemantics(item(0, 'mark')).label, 'Select Info icon');
      expect(t.getSemantics(item(1, 'mark')).label, 'Select Workshop date');
      expect(item(0, 'hint'), findsOneWidget);
      expect(item(1, 'hint'), findsNothing);
      expect(find.text('Saved'), findsOneWidget);
    },
  );

  testWidgets(
    'App layout has no selection labels and leaves decorative icons silent',
    (t) async {
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: HugVisualBlock(
              node: notes(),
              render: (_) => throw StateError('Unexpected tool'),
            ),
          ),
        ),
      );
      final star = t.widget<Icon>(find.byIcon(Icons.star));
      expect(star.semanticLabel, isNull);
      expect(
        t.widget<Icon>(find.byIcon(Icons.warning_amber)).semanticLabel,
        'Check tools',
      );
      expect(find.bySemanticsLabel(RegExp('Select ')), findsNothing);
      expect(find.bySemanticsLabel('Before details'), findsNothing);
    },
  );

  testWidgets('Unknown content is inert and never interpreted as a form', (
    t,
  ) async {
    await show(t, [
      {
        'id': 'future',
        'kind': 'future_role',
        'text': 'Private sample',
        'form': {'title': 'Do not call'},
      },
    ]);
    expect(find.text('Unsupported component.'), findsNWidgets(2));
    for (final pane in [0, 1]) {
      expect(
        t.getSemantics(item(pane, 'future')).label,
        'Select Unsupported component',
      );
      expect(
        find.descendant(
          of: item(pane, 'future'),
          matching: find.byType(HugForm),
        ),
        findsNothing,
      );
    }
    expect(find.text('Do not call'), findsNothing);
    expect(find.text('Saved'), findsOneWidget);
  });
}
