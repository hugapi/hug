import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show visualSource;
import 'visual_responsive_test.dart' show click, preview;

Future<List<Data>> open(WidgetTester t) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = const Size(1460, 940);
  addTearDown(t.view.reset);
  final source = visualSource();
  source['design']['blocks'] = <Data>[
    {'id': 'panel', 'kind': 'column', 'label': 'Details', 'gap': 12},
  ];
  final reviews = <Data>[];
  await t.pumpWidget(
    Studio(
      request: (request) async {
        if (request['op'] == 'project') {
          return {
            'ok': true,
            'result': {
              'version': 1,
              'targets': <Data>[],
              'adaptive': {'visual': source},
            },
          };
        }
        expect(request['op'], 'adaptive_layout');
        expect(request.containsKey('digest'), isFalse);
        final block = request['visual']['blocks'].single as Data;
        reviews.add(block);
        return {
          'ok': true,
          'result': {'diff': '+gap = ${block['gap']}', 'digest': 'review'},
        };
      },
    ),
  );
  await t.pumpAndSettle();
  await click(t, find.widgetWithText(ListTile, 'Details'));
  await click(t, find.text('Size & spacing'));
  return reviews;
}

Finder input(String name) => find.byWidgetPredicate(
  (w) => w is TextField && w.decoration?.labelText == name,
);

Future<void> save(WidgetTester t, LogicalKeyboardKey modifier) async {
  await t.sendKeyDownEvent(modifier);
  await t.sendKeyEvent(LogicalKeyboardKey.keyS);
  await t.sendKeyUpEvent(modifier);
  await t.pump();
  await t.pump(const Duration(milliseconds: 400));
}

void main() {
  testWidgets('Ctrl+S reviews the pending size, cancel and undo once', (
    t,
  ) async {
    final reviews = await open(t);
    await t.enterText(input('Gap'), '28');
    await save(t, LogicalKeyboardKey.controlLeft);
    expect(reviews.single['gap'], 28);
    await t.tap(find.text('Cancel'));
    await t.pumpAndSettle();
    expect(preview(t).blocks.first['gap'], 28);
    await click(t, find.byTooltip('Undo'));
    expect(preview(t).blocks.first['gap'], 12);
    expect(reviews, hasLength(1));
  });

  testWidgets(
    'Cmd+S blocks invalid size even in a dirty draft, then accepts reset',
    (t) async {
      final reviews = await open(t);
      await t.enterText(input('Padding'), '17');
      await t.testTextInput.receiveAction(TextInputAction.done);
      await t.pumpAndSettle();
      expect(preview(t).blocks.first['padding'], 17);
      await t.enterText(input('Gap'), '129');
      await save(t, LogicalKeyboardKey.metaLeft);
      expect(reviews, isEmpty);
      expect(find.text('Use 0 to 128.'), findsOneWidget);
      expect(t.widget<TextField>(input('Gap')).focusNode!.hasFocus, isTrue);
      expect(t.widget<TextField>(input('Gap')).controller!.text, '129');
      await t.enterText(input('Gap'), '');
      await save(t, LogicalKeyboardKey.metaLeft);
      expect(reviews.single.containsKey('gap'), isFalse);
      expect(reviews.single['padding'], 17);
    },
  );
}
