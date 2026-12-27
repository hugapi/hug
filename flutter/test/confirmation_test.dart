import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const prompt = 'Send this code to the next station?';
Widget app(
  List<String> calls, {
  Object? message = prompt,
  String label = 'Code',
  bool inert = false,
  bool destructive = false,
  bool remove = false,
  Completer<Map<String, dynamic>>? pending,
}) => MaterialApp(
  theme: hugTheme(Brightness.light),
  home: Scaffold(
    body: SingleChildScrollView(
      child: Column(
        children: [
          if (!remove)
            HugForm(
              key: const Key('owner'),
              inert: inert,
              form: {
                'id': 'dispatch',
                'title': 'Dispatch',
                'confirmation': message,
                'destructive': destructive,
                'fields': [
                  {'name': 'code', 'kind': 'str', 'label': label},
                ],
              },
              submit: (values) async {
                calls.add(values['code']);
                if (pending != null) return pending.future;
                return {'result': 'Accepted'};
              },
            ),
          HugForm(
            key: const Key('sibling'),
            form: const {
              'id': 'other',
              'title': 'Other',
              'fields': [
                {'name': 'note', 'kind': 'str', 'label': 'Note'},
              ],
            },
            submit: (values) async => {'result': 'Other saved'},
          ),
        ],
      ),
    ),
  ),
);

void main() {
  Finder submit() => find.widgetWithText(FilledButton, 'Dispatch');
  Future<void> review(WidgetTester t) async {
    await t.tap(submit());
    await t.pumpAndSettle();
    expect(find.text(prompt), findsOneWidget);
  }

  testWidgets(
    'A destructive action announces its intent and defaults to Cancel',
    (t) async {
      final calls = <String>[];
      await t.pumpWidget(app(calls, destructive: true));
      expect(find.text('Destructive action'), findsOneWidget);
      await t.enterText(find.byType(TextField).first, 'keep');
      await review(t);
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(find.text(prompt), findsNothing);
      expect(calls, isEmpty);
      expect(find.text('keep'), findsOneWidget);
      await review(t);
      await t.tap(find.text('Confirm'));
      await t.pumpAndSettle();
      expect(calls, ['keep']);
    },
  );

  testWidgets(
    'Cancel, Escape and double clicks preserve both drafts and require one approval',
    (t) async {
      final calls = <String>[];
      final pending = Completer<Map<String, dynamic>>();
      await t.pumpWidget(app(calls, pending: pending));
      await t.enterText(find.byType(TextField).last, 'working draft');
      await t.enterText(find.byType(TextField).first, '007');
      await review(t);
      expect(calls, isEmpty);
      await t.sendKeyEvent(LogicalKeyboardKey.escape);
      await t.pumpAndSettle();
      expect(t.widget<FilledButton>(submit()).focusNode!.hasFocus, isTrue);
      await review(t);
      await t.tap(find.text('Cancel'));
      await t.pumpAndSettle();
      expect(calls, isEmpty);
      final press = t.widget<FilledButton>(submit()).onPressed!;
      press();
      press();
      await t.pumpAndSettle();
      expect(find.byType(AlertDialog, skipOffstage: false), findsOneWidget);
      expect(calls, isEmpty);
      final confirm = t
          .widget<FilledButton>(find.widgetWithText(FilledButton, 'Confirm'))
          .onPressed!;
      confirm();
      confirm();
      await t.pumpAndSettle();
      expect(calls, ['007']);
      press();
      expect(calls, ['007']);
      pending.complete({'result': 'Accepted'});
      await t.pumpAndSettle();
      expect(find.text('Accepted'), findsOneWidget);
      expect(find.text('working draft'), findsOneWidget);
      expect(find.text('007'), findsOneWidget);
    },
  );

  testWidgets('An edit queued before the modal cancels pending approval', (
    t,
  ) async {
    final calls = <String>[];
    await t.pumpWidget(app(calls));
    final input = t.widget<TextField>(find.byType(TextField).first);
    await review(t);
    input.controller!.text = 'changed';
    input.onChanged!('changed');
    await t.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
    expect(find.text('changed'), findsOneWidget);
    expect(calls, isEmpty);
  });

  testWidgets(
    'Stale prompt, label, inert change and disposed owner cancel the exact dialog',
    (t) async {
      final calls = <String>[];
      for (final replaced in [
        app(calls, message: 'Changed'),
        app(calls, label: 'New code'),
        app(calls, inert: true),
        app(calls, remove: true),
      ]) {
        await t.pumpWidget(app(calls));
        await review(t);
        await t.pumpWidget(replaced);
        await t.pumpAndSettle();
        expect(find.byType(AlertDialog), findsNothing);
        expect(find.text('Note'), findsOneWidget);
        expect(calls, isEmpty);
      }
    },
  );

  testWidgets(
    'Malformed confirmations never dispatch and inert controls do not request approval',
    (t) async {
      final calls = <String>[];
      for (final malformed in [' ', 'x' * 257, 5]) {
        await t.pumpWidget(app(calls, message: malformed));
        await t.tap(submit());
        await t.pumpAndSettle();
        expect(find.byType(AlertDialog), findsNothing);
        expect(find.textContaining('Check the confirmation'), findsOneWidget);
        expect(calls, isEmpty);
      }
      await t.pumpWidget(app(calls, inert: true));
      expect(t.widget<FilledButton>(submit()).onPressed, isNull);
      await t.pumpWidget(app(calls, message: null));
      await t.tap(submit());
      await t.pumpAndSettle();
      expect(find.byType(AlertDialog), findsNothing);
      expect(calls, ['']);
    },
  );
}
