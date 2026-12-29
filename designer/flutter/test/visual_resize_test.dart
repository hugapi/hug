import 'package:flutter/gestures.dart' show PointerDeviceKind;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_preview.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_responsive_test.dart' show open, click, preview;
import 'visual_keyboard_test.dart' show press;

Finder grip(int pane) => find.byKey(ValueKey('resize:$pane:box'));
const Data box = {
  'kind': 'card',
  'id': 'box',
  'label': 'Panel',
  'min_width': 200,
  'max_width': 200,
  'min_height': 80,
  'max_height': 80,
  'padding': 6,
  'children': <Data>[
    {'kind': 'text', 'id': 'info', 'text': 'Hello'},
  ],
};
Future<void> setup(WidgetTester t, [Data item = box]) async {
  await open(t, 1540, [item]);
  await click(t, find.byKey(const ValueKey('layer:box')));
  expect(grip(0), findsOneWidget);
}

Data node(WidgetTester t) => preview(t).blocks.first;
Size size(WidgetTester t) =>
    t.state<VisualPreviewState>(find.byType(VisualPreview)).selectedSize!;
double scaleOf(WidgetTester t, Finder f) =>
    (t.getTopRight(f).dx - t.getTopLeft(f).dx) / t.getSize(f).width;

void main() {
  testWidgets(
    'A target size protects just the matching pane from shared drags',
    (t) async {
      await setup(t, {
        ...box,
        'variants': {
          'narrow': {'width': 296},
        },
      });
      expect(grip(1), findsNothing);
      expect(
        find.byTooltip(
          'Target size active. Edit or reset it in Style → Target filters.',
        ),
        findsOneWidget,
      );
      final gesture = await t.startGesture(t.getCenter(grip(0)));
      await gesture.moveBy(const Offset(70, 0));
      await t.pumpAndSettle();
      await gesture.up();
      await t.pumpAndSettle();
      expect(node(t)['max_width'], greaterThan(200));
      expect(node(t)['variants']['narrow']['width'], 296);
      expect(grip(1), findsNothing);
    },
  );

  testWidgets(
    'Actual size drag preserves the other axis and target-specific padding',
    (t) async {
      final item = {
        ...box,
        'min_width': 120,
        'variants': {
          'narrow': {'padding': 8},
        },
      };
      await setup(t, item);
      await click(t, find.byTooltip('Preview 1 display options'));
      await click(t, find.text('Actual size'));
      expect(scaleOf(t, grip(0)), closeTo(1, .01));
      final gesture = await t.startGesture(t.getCenter(grip(0)));
      await gesture.moveBy(const Offset(1, 48));
      await t.pumpAndSettle();
      await gesture.up();
      await t.pumpAndSettle();
      expect(node(t), {...item, 'min_height': 128, 'max_height': 128});
    },
  );

  testWidgets(
    'A selection change during drag cancels without creating history',
    (t) async {
      await setup(t);
      final gesture = await t.startGesture(t.getCenter(grip(0)));
      await gesture.moveBy(const Offset(70, 0));
      await t.pumpAndSettle();
      expect(size(t).width, greaterThan(200));
      preview(t).onSelect('info');
      await t.pumpAndSettle();
      await gesture.up();
      await t.pumpAndSettle();
      expect(node(t), box);
      expect(preview(t).selected, 'info');
      expect(find.textContaining('Esc cancels'), findsNothing);
      expect(t.takeException(), isNull);
    },
  );

  for (final align in ['center', 'end']) {
    testWidgets(
      'The $align edge tracks a horizontal drag and leaves height alone',
      (t) async {
        final before = {...box, 'align': align, 'min_height': 30};
        await setup(t, before);
        final h = grip(0);
        final zoom = scaleOf(t, h);
        final slot = find.byKey(const ValueKey('select:0:box'));
        final edge = align == 'end' ? t.getTopLeft(h).dx : t.getTopRight(h).dx;
        final expected = align == 'end'
            ? t.getTopRight(slot).dx - 200 * zoom
            : t.getCenter(slot).dx + 100 * zoom;
        expect(edge, closeTo(expected, .1));
        final by = align == 'end' ? -80.0 : 40.0;
        final gesture = await t.startGesture(
          t.getCenter(h),
          kind: PointerDeviceKind.mouse,
        );
        await gesture.moveBy(Offset(by * zoom, 0));
        await t.pumpAndSettle();
        await gesture.up();
        await t.pumpAndSettle();
        expect(node(t), {...before, 'min_width': 280, 'max_width': 280});
      },
    );
  }

  testWidgets(
    'A clipped fixed width starts from its saved value and cancellation is local',
    (t) async {
      final original = {...box, 'min_width': 520, 'max_width': 520};
      await setup(t, original);
      final h = grip(1);
      final zoom = scaleOf(t, h);
      final gesture = await t.startGesture(t.getCenter(h));
      await gesture.moveBy(Offset(-110 * zoom, 0));
      await t.pumpAndSettle();
      expect(find.textContaining('Width 410 px'), findsOneWidget);
      await gesture.cancel();
      await t.pumpAndSettle();
      expect(node(t), original);
      expect(find.textContaining('Width 410 px'), findsNothing);
    },
  );

  testWidgets('Resizing a linked use preserves the definition and children', (
    t,
  ) async {
    const link = {'id': 'link', 'kind': 'reuse', 'target': 'box'};
    await open(t, 1540, [box, link]);
    await click(t, find.byKey(const ValueKey('layer:link')));
    final h = find.byKey(const ValueKey('resize:0:link'));
    final zoom = scaleOf(t, h);
    final gesture = await t.startGesture(t.getCenter(h));
    await gesture.moveBy(Offset(90 * zoom, 0));
    await t.pumpAndSettle();
    await gesture.up();
    await t.pumpAndSettle();
    expect(preview(t).blocks.take(2), [
      box,
      {...link, 'min_width': 290, 'max_width': 290},
    ]);
  });

  testWidgets(
    'Preview drag measures logical pixels at fit zoom and commits once',
    (t) async {
      await setup(t);
      final handle = grip(0);
      final scale = scaleOf(t, handle);
      expect(
        t.getTopRight(handle).dx - t.getTopLeft(handle).dx,
        closeTo(28, .01),
      );
      expect(scale, lessThan(1));
      final second = t.getCenter(grip(1));
      final gesture = await t.startGesture(t.getCenter(handle));
      await gesture.moveBy(Offset(40 * scale, 20 * scale));
      await t.pumpAndSettle();
      await gesture.moveBy(Offset(60 * scale, 30 * scale));
      await t.pumpAndSettle();
      expect(size(t), const Size(300, 130));
      expect(t.getCenter(grip(1)).dx, greaterThan(second.dx));
      expect(node(t), box);
      await gesture.up();
      await t.pumpAndSettle();
      expect(node(t), {
        ...box,
        'min_width': 300,
        'max_width': 300,
        'min_height': 130,
        'max_height': 130,
      });
      await click(t, find.byTooltip('Undo'));
      expect(node(t), box);
      await click(t, find.byTooltip('Redo'));
      expect(node(t)['max_width'], 300);
    },
  );
  testWidgets('Cancel leaves the saved range and keyboard updates one axis', (
    t,
  ) async {
    final original = {...box, 'min_height': 30, 'min_width': 140};
    await setup(t, original);
    final gesture = await t.startGesture(t.getCenter(grip(1)));
    await gesture.moveBy(const Offset(70, 0));
    await t.pumpAndSettle();
    expect(size(t).width, greaterThan(200));
    await press(t, LogicalKeyboardKey.escape);
    await gesture.up();
    await t.pumpAndSettle();
    expect(node(t), original);
    await t.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
    await press(t, LogicalKeyboardKey.arrowRight);
    await t.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
    expect(node(t), {...original, 'min_width': 210, 'max_width': 210});
  });
  testWidgets('Exact sizes validate, keep unrelated ranges and reset', (
    t,
  ) async {
    final original = {...box, 'min_height': 30};
    await setup(t, original);
    await click(t, grip(0));
    final field = find.widgetWithText(TextFormField, 'Shared width');
    await t.enterText(field, '4500');
    await click(t, find.text('Apply size'));
    expect(find.text('Use 1 to 4096.'), findsOneWidget);
    await t.enterText(field, '225');
    await click(t, find.text('Apply size'));
    expect(node(t), {...original, 'min_width': 225, 'max_width': 225});
    await click(t, grip(1));
    await click(t, find.text('Reset both'));
    expect(
      node(t),
      {...box}
        ..removeWhere((k, _) => k.startsWith('min_') || k.startsWith('max_')),
    );
  });
}
