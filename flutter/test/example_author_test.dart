import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  const browse = {
    'page': 'browse',
    'options': ['New example', 'Domestic'],
  };
  const edit = {
    'page': 'edit',
    'hint': 'Enter JSON.',
    'fields': [
      {'key': 'name', 'label': 'Example name', 'value': 'Domestic'},
      {'key': 'weight', 'label': 'Weight', 'value': '2'},
      {'key': 'expected', 'label': 'Expected', 'value': '2.5'},
    ],
  };
  const review = {
    'page': 'review',
    'name': 'Domestic',
    'inputs': '{"weight":2}',
    'expected': '2.5',
    'adapters': 'cli',
    'method': 'Return assertion',
    'canRun': true,
  };
  const save = {
    'page': 'save',
    'title': 'Insert at byte 10',
    'edit': ',\n  {"expected": 2.5}\n',
  };
  final calls = <Data>[];
  Future<void> open(WidgetTester tester, List<FutureOr<Data>> replies) async {
    calls.clear();
    await tester.pumpWidget(
      Application(
        request: (message) async {
          calls.add(message);
          final index = calls.length - 1;
          final page = <String, dynamic>{
            'step': 'opaque-$index',
            'target': 'parcel.py:quote',
            ...await replies[index],
          };
          return index == 0 ? {'example_author': page} : page;
        },
      ),
    );
    await tester.pumpAndSettle();
  }

  Future<void> press(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.pumpAndSettle();
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<void> confirm(WidgetTester tester, String label, String word) async {
    final count = calls.length;
    await press(tester, label);
    final field = find.descendant(
      of: find.byType(AlertDialog),
      matching: find.byType(EditableText),
    );
    expect(tester.widget<EditableText>(field).controller.text, isEmpty);
    await tester.enterText(field, word.toLowerCase());
    await tester.pump();
    expect(
      tester
          .widget<FilledButton>(find.widgetWithText(FilledButton, word))
          .onPressed,
      isNull,
    );
    expect(calls, hasLength(count));
    await tester.enterText(field, word);
    await tester.pump();
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(calls, hasLength(count + 1));
    expect(calls.last, {
      'action': word.toLowerCase(),
      'step': 'opaque-${count - 1}',
      'confirm': word,
    });
  }

  testWidgets(
    'independent expectation survives a mismatch and three fresh confirmations',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(340, 510));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await open(tester, [
        browse,
        edit,
        review,
        {...review, 'observed': 'Mismatch, got 4'},
        save,
        {'page': 'done', 'message': 'Saved Domestic.'},
      ]);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(calls.last, {'action': 'choose', 'step': 'opaque-0', 'index': 0});
      await press(tester, 'Review example');
      expect(find.textContaining('real files'), findsOneWidget);
      await press(tester, 'Run example');
      await tester.enterText(find.byType(TextField), 'RUN');
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(calls, hasLength(3));
      await confirm(tester, 'Run example', 'RUN');
      expect(find.text('Mismatch, got 4'), findsOneWidget);
      expect(find.text('2.5'), findsOneWidget);
      await confirm(tester, 'Approve expectation', 'APPROVE');
      expect(find.text(save['edit']!), findsOneWidget);
      await confirm(tester, 'Save example', 'SAVE');
      expect(find.text('Saved Domestic.'), findsOneWidget);
      expect(find.byType(FilledButton), findsNothing);
    },
  );

  testWidgets('reopen, correct raw text and send only current fields', (
    tester,
  ) async {
    await open(tester, [
      browse,
      edit,
      {
        ...edit,
        'error': 'Invalid weight',
        'fields': [
          {'key': 'weight', 'label': 'Weight', 'value': '2.'},
        ],
      },
      {...review, 'canRun': false},
      edit,
      {'page': 'cancelled', 'message': 'Discarded.'},
    ]);
    await press(tester, 'Domestic');
    expect(calls.last['index'], 1);
    await tester.enterText(find.byType(TextFormField).at(1), '2.');
    await press(tester, 'Review example');
    expect(calls.last, {
      'action': 'review',
      'step': 'opaque-1',
      'values': {'name': 'Domestic', 'weight': '2.', 'expected': '2.5'},
    });
    expect(find.text('Invalid weight'), findsOneWidget);
    expect(find.text('2.'), findsOneWidget);
    await tester.enterText(find.byType(TextFormField), '2.00');
    await press(tester, 'Review example');
    expect(calls.last['values'], {'weight': '2.00'});
    expect(find.text('Run example'), findsNothing);
    await press(tester, 'Edit');
    expect(calls.last, {'action': 'edit', 'step': 'opaque-3'});
    await press(tester, 'Cancel');
    expect(calls.last, {'action': 'cancel', 'step': 'opaque-4'});
    expect(find.text('Discarded.'), findsOneWidget);
  });

  testWidgets('Tab reaches review and a server refusal ends the session', (
    tester,
  ) async {
    await open(tester, [
      edit,
      {'page': 'error', 'message': 'Source changed. Reopen the example.'},
    ]);
    for (var i = 0; i < 3; i++) {
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
    }
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(calls.last['action'], 'review');
    expect(find.text('Source changed. Reopen the example.'), findsOneWidget);
    expect(find.text('You can close this window.'), findsOneWidget);
    expect(find.byType(TextFormField), findsNothing);
  });

  testWidgets(
    'pending save blocks duplicates and a lost reply stops without retry',
    (tester) async {
      final reply = Completer<Data>();
      await open(tester, [save, reply.future]);
      await press(tester, 'Save example');
      await tester.enterText(find.byType(TextField), 'SAVE');
      await tester.pump();
      await tester.tap(find.widgetWithText(FilledButton, 'SAVE'));
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
      await tester.pump();
      expect(find.byType(LinearProgressIndicator), findsOneWidget);
      await tester.tap(find.text('Save example'));
      await tester.tap(find.text('Cancel'));
      reply.completeError(StateError('sensitive details'));
      await tester.pumpAndSettle();
      expect(calls, hasLength(2));
      expect(find.textContaining('Check the outcome'), findsOneWidget);
      expect(find.textContaining('sensitive details'), findsNothing);
      expect(find.text('Cancel'), findsNothing);
    },
  );
}
