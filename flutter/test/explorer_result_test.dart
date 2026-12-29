import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  late List<String> actions;
  Future<void> key(
    WidgetTester tester,
    LogicalKeyboardKey key, {
    bool control = false,
  }) async {
    if (control) await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(key);
    if (control) await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
  }

  Future<void> inspect(
    WidgetTester tester,
    Object value, {
    bool partial = false,
    double width = 375,
  }) async {
    await tester.binding.setSurfaceSize(Size(width, 720));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    actions = [];
    await tester.pumpWidget(
      Application(
        request: (message) async {
          actions.add(message['action']);
          return switch (message['action']) {
            'open' => {
              'explorer': <String, dynamic>{
                'module': 'json',
                'symbol': 'loads',
                'modules': [
                  {'name': 'json', 'kind': 'module'},
                ],
                'reviewed': {
                  'json': ['loads'],
                },
              },
            },
            'describe' => {
              'name': 'json',
              'symbols': [
                {
                  'name': 'loads',
                  'kind': 'function',
                  'parameters': [
                    {'name': 's', 'control': 'text', 'required': true},
                  ],
                },
              ],
            },
            'run' => {'result': value, 'truncated': partial},
            _ => throw StateError('Unexpected action'),
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, '[]');
    await key(tester, LogicalKeyboardKey.enter, control: true);
    await key(tester, LogicalKeyboardKey.keyI, control: true);
    await key(tester, LogicalKeyboardKey.enter);
  }

  final search = find.widgetWithText(TextField, 'Find a path or value');

  testWidgets('Enter on a miss keeps the search input ready for typing', (
    tester,
  ) async {
    await inspect(tester, List.generate(9, (i) => {'city': i}), width: 320);
    await key(tester, LogicalKeyboardKey.tab);
    final field = tester.widget<TextField>(search);
    tester.testTextInput.enterText('x');
    await tester.pumpAndSettle();
    expect(find.text('No matches in the displayed values.'), findsOneWidget);
    // An unhandled key can reach the browser and blur its native input.
    expect(await tester.sendKeyDownEvent(LogicalKeyboardKey.enter), isTrue);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(field.focusNode!.hasPrimaryFocus, isTrue);
    tester.testTextInput.enterText('${field.controller!.text}x');
    await tester.pumpAndSettle();
    expect(field.controller!.text, 'xx');
    expect(
      await tester.sendKeyDownEvent(LogicalKeyboardKey.numpadEnter),
      isTrue,
    );
    await tester.sendKeyUpEvent(LogicalKeyboardKey.numpadEnter);
    await key(tester, LogicalKeyboardKey.escape);
    expect(field.controller!.text, isEmpty);
    expect(actions, ['open', 'describe', 'run']);
  });

  testWidgets('equal values keep distinct index and string key paths', (
    tester,
  ) async {
    await inspect(tester, [
      ['other', 'same'],
      {'1': 'same', 'int:1': 'same'},
      ...List.generate(5, (i) => i),
    ]);
    await tester.enterText(search, 'same');
    await tester.pumpAndSettle();
    for (final path in [r'$[0][1]', r'$[1]["1"]', r'$[1]["int:1"]']) {
      expect(find.text('$path  ·  "same"'), findsOneWidget);
    }
    expect(actions, ['open', 'describe', 'run']);
  });

  testWidgets(
    'keyboard search opens the exact nested value without another call',
    (tester) async {
      await inspect(
        tester,
        List.generate(
          36,
          (i) => {
            'city': 'North $i',
            'a.b"': [i],
          },
        ),
      );
      expect(find.textContaining('city: "North 35"'), findsOneWidget);
      await key(tester, LogicalKeyboardKey.tab);
      expect(tester.testTextInput.isVisible, isTrue);
      await tester.enterText(search, 'north 35');
      await tester.pumpAndSettle();
      expect(find.text(r'$[35]["city"]  ·  "North 35"'), findsOneWidget);
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(find.text(r'$[35]["city"]'), findsOneWidget);
      expect(find.text('Keep value'), findsOneWidget);
      await key(tester, LogicalKeyboardKey.escape);
      expect(tester.widget<TextField>(search).focusNode!.hasFocus, isTrue);
      await tester.enterText(search, r'$[12]["a.b\""]');
      await tester.pumpAndSettle();
      expect(find.text(r'$[12]["a.b\""][0]  ·  12'), findsOneWidget);
      await key(tester, LogicalKeyboardKey.escape);
      expect(find.textContaining('city: "North 35"'), findsOneWidget);
      expect(actions, ['open', 'describe', 'run']);
    },
  );

  testWidgets(
    'partial matrix search reports misses and only offers preview copy',
    (tester) async {
      await inspect(
        tester,
        List.generate(20, (i) => [i, i * 10]),
        partial: true,
        width: 1280,
      );
      expect(find.text('Displayed rows × columns · 20 × 2'), findsOneWidget);
      expect(find.text('19 · 190'), findsOneWidget);
      expect(
        tester.getTopLeft(find.textContaining('Incomplete preview')).dy,
        lessThan(tester.getTopLeft(search).dy),
      );
      await tester.enterText(search, 'absent');
      await tester.pumpAndSettle();
      expect(find.text('No matches in the displayed values.'), findsOneWidget);
      await tester.tap(find.byTooltip('Clear search'));
      await tester.pumpAndSettle();
      expect(find.text('19 · 190'), findsOneWidget);
      await tester.enterText(search, '190');
      await tester.pumpAndSettle();
      await tester.tap(find.text(r'$[19][1]  ·  190'));
      await tester.pumpAndSettle();
      expect(find.text('Copy preview value'), findsOneWidget);
      expect(find.text('Keep value'), findsNothing);
      expect(actions, ['open', 'describe', 'run']);
    },
  );

  testWidgets('hidden entries do not imply an empty mapping', (tester) async {
    await inspect(tester, <String, dynamic>{}, partial: true);
    expect(find.text('No values are visible in this preview.'), findsOneWidget);
    expect(find.text('This mapping is empty.'), findsNothing);
    expect(search, findsNothing);
  });

  testWidgets('an empty list has no selection instructions', (tester) async {
    await inspect(tester, []);
    expect(find.text('This list is empty.'), findsOneWidget);
    expect(find.textContaining('Select a value'), findsNothing);
    expect(search, findsNothing);
  });
}
