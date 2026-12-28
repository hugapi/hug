import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  Future<void> tap(WidgetTester tester, String label) async {
    await tester.pumpAndSettle();
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.pumpAndSettle();
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  testWidgets('show a new row and reveal the first invalid pair on Apply', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(320, 500));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final actions = <String>[];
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
                    {'name': 'kwds', 'control': 'json', 'kind': 'VAR_KEYWORD'},
                  ],
                },
              ],
            },
            _ => throw StateError('Unexpected action'),
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    final values = {for (var i = 0; i < 18; i++) 'field$i': i};
    final input = find.widgetWithText(TextField, 'kwds');
    await tester.enterText(input, jsonEncode(values));
    await tap(tester, 'Edit as rows');
    final rows = find.byType(TextFormField);
    void focused(int number) {
      final field = find.widgetWithText(TextField, 'Key and value $number');
      expect(field.hitTestable(), findsOneWidget);
      expect(tester.widget<TextField>(field).focusNode!.hasFocus, isTrue);
    }

    await tester.enterText(rows.first, 'bad');
    await tap(tester, 'Add pair');
    focused(19);
    await tap(tester, 'Apply');
    focused(1);
    expect(find.textContaining('Enter one pair').hitTestable(), findsOneWidget);
    await tester.enterText(rows.first, '"field0":100');
    await tap(tester, 'Apply');
    focused(19);
    await tester.tap(find.byTooltip('Remove row 19'));
    await tester.pumpAndSettle();
    focused(18);
    await tap(tester, 'Apply');
    values['field0'] = 100;
    expect(find.text(jsonEncode(values)), findsOneWidget);
    expect(actions, ['open', 'describe']);
  });
}
