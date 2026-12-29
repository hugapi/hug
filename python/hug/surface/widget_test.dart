import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:APP_NAME/main.dart';

void main() {
  testWidgets('empty board opens with an add action', (tester) async {
    final directory = Directory.systemTemp.createTempSync();
    addTearDown(() => directory.deleteSync(recursive: true));
    await tester.pumpWidget(
      Surface({
        'title': 'New project',
        'tokens': <String, dynamic>{},
        'root': {'kind': 'board', 'key': 'empty', 'items': []},
      }, directory),
    );
    expect(find.text('Add card'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.tap(find.text('Add card'));
    await tester.pumpAndSettle();
    expect(find.byType(TextFormField), findsOneWidget);
  });

  testWidgets('keyboard movement and local undo return to the same position', (
    tester,
  ) async {
    final directory = Directory.systemTemp.createTempSync();
    addTearDown(() => directory.deleteSync(recursive: true));
    await tester.pumpWidget(
      Surface({
        'title': 'Planning',
        'tokens': <String, dynamic>{},
        'root': {
          'kind': 'board',
          'key': 'trip',
          'items': [
            {'title': 'Coast', 'detail': 'Walk', 'x': 2, 'y': 3},
          ],
        },
      }, directory),
    );
    final card = find.text('Coast');
    final start = tester.getTopLeft(card);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
    await tester.pump();
    expect(tester.getTopLeft(card).dx, greaterThan(start.dx));
    await tester.tap(find.text('Undo'));
    await tester.pump();
    expect(tester.getTopLeft(card), start);
    await tester.runAsync(() async {
      for (var i = 0; i < 100; i++) {
        if (find.text('Saved on this device').evaluate().isNotEmpty) break;
        await Future<void>.delayed(const Duration(milliseconds: 5));
      }
    });
    await tester.pump();
  });

  testWidgets('local arithmetic changes and resets without an action', (
    tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: Calculation({
            'title': 'Print run',
            'inputs': {
              'copies': {'label': 'Copies', 'min': 1, 'max': 9, 'initial': 3},
            },
            'outputs': {
              'Margin': [
                '*',
                'copies',
                ['-', 30, 12],
              ],
            },
          }),
        ),
      ),
    );
    expect(find.text('Margin · 54'), findsOneWidget);
    final slider = tester.getSemantics(find.byType(Slider)).getSemanticsData();
    expect(slider.label, 'Copies');
    expect(slider.value, '3');
    expect(slider.increasedValue, '4');
    await tester.tap(find.byType(Slider));
    await tester.pumpAndSettle();
    expect(find.text('Margin · 90'), findsOneWidget);
    await tester.tap(find.text('Reset inputs'));
    await tester.pumpAndSettle();
    expect(find.text('Margin · 54'), findsOneWidget);
  });

  testWidgets('projected inputs are editable without granting a submission', (
    tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: PreviewForm({
            'fields': [
              {
                'name': 'memo',
                'type': 'str',
                'control': 'textarea',
                'label': 'Notes',
                'hint': 'No personal data',
                'rows': 3,
                'required': true,
              },
              {
                'name': 'rush',
                'type': 'bool',
                'control': 'select',
                'label': 'Rush order',
                'required': true,
              },
              {
                'name': 'box',
                'type': 'bool',
                'control': 'select',
                'label': 'Package',
                'required': false,
              },
            ],
            'button': 'Send',
            'action': null,
          }),
        ),
      ),
    );
    final notes = find.byKey(const ValueKey('memo'));
    await tester.enterText(notes, 'Paper');
    await tester.tap(find.text('Choose yes or no'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yes').last);
    await tester.pumpAndSettle();
    expect(find.text('Paper'), findsOneWidget);
    expect(find.text('No personal data'), findsOneWidget);
    expect(find.text('Yes'), findsOneWidget);
    expect(find.text('Use Python default'), findsOneWidget);
    expect(
      tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
      isNull,
    );
  });
}
