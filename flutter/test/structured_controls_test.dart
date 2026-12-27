import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets(
    'Lists preserve duplicates, empty items and null across inserts and validation',
    (tester) async {
      final saved = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: HugForm(
                form: const {
                  'id': 'reserve',
                  'title': 'Event',
                  'fields': [
                    {
                      'name': 'event.minutes',
                      'label': 'Event · Minutes',
                      'kind': 'int',
                    },
                    {
                      'name': 'tags',
                      'label': 'Tags',
                      'kind': 'strings',
                      'max_items': 3,
                    },
                    {
                      'name': 'notes',
                      'label': 'Notes',
                      'kind': 'strings',
                      'max_items': 3,
                      'nullable': true,
                    },
                  ],
                  'button': 'Save',
                  'clear_on_success': ['tags'],
                  'focus_on_success': 'tags',
                },
                submit: (values) async {
                  saved.add(values);
                  if (saved.length == 1) {
                    return {
                      'errors': {'event.minutes': 'Use minutes'},
                    };
                  }
                  return {'result': 'Saved'};
                },
              ),
            ),
          ),
        ),
      );
      Future<void> tap(Finder target) async {
        await tester.pumpAndSettle();
        await Scrollable.ensureVisible(tester.element(target), alignment: 0.5);
        await tester.pumpAndSettle();
        await tester.tap(target);
        await tester.pumpAndSettle();
      }

      Finder field(int index) => find.byType(TextField).at(index);
      bool focused(int index) =>
          tester.widget<TextField>(field(index)).focusNode!.hasFocus;
      await tester.enterText(field(0), 'bad');
      await tap(find.text('Add item to Tags'));
      expect(focused(1), isTrue);
      const phrase = '  alpha,\nbeta  ';
      await tester.enterText(field(1), phrase);
      await tap(find.bySemanticsLabel('Insert before Tags 1'));
      expect(focused(1), isTrue);
      await tap(find.text('Add item to Tags'));
      expect(focused(3), isTrue);
      await tester.enterText(field(3), phrase);
      expect(find.text('Maximum of 3 items.'), findsOneWidget);
      await tap(find.text('Save'));
      expect(focused(0), isTrue);
      expect(saved.single['tags'], ['', phrase, phrase]);
      expect(saved.single['notes'], isNull);
      await tester.enterText(field(0), '7');
      await tap(find.bySemanticsLabel('Remove Tags 2'));
      expect(focused(2), isTrue);
      await tap(find.text('Use null for Notes'));
      await tap(find.text('Save'));
      expect(saved.last['tags'], ['', phrase]);
      expect(saved.last['notes'], isEmpty);
      expect(find.byType(TextField), findsOneWidget);
      final add = tester.widget<TextButton>(
        find.ancestor(
          of: find.text('Add item to Tags'),
          matching: find.byWidgetPredicate((widget) => widget is TextButton),
        ),
      );
      expect(add.focusNode!.hasFocus, isTrue);
      await tap(find.text('Save'));
      expect(saved.last['tags'], isEmpty);
    },
  );
  testWidgets(
    'Clock selection restores field focus and preserves typed precision on confirmation',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: HugForm(
                form: const {
                  'id': 'event',
                  'title': 'Schedule',
                  'button': 'Save',
                  'fields': [
                    {
                      'name': 'at',
                      'label': 'At',
                      'kind': 'time',
                      'default': '09:30:05.123',
                    },
                  ],
                },
                submit: (_) async =>
                    throw StateError('No automatic submission'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.bySemanticsLabel('Choose At'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      final clock = tester.widget<TextField>(find.byType(TextField));
      expect(clock.controller!.text, '09:30:05.123');
      expect(clock.focusNode!.hasFocus, isTrue);
    },
  );
}
