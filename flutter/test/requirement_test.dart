import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const noteMessage = 'Add a note when flagged.';
const flag = {'name': 'item.flag', 'label': 'Flag', 'kind': 'bool'};
const note = {
  'name': 'item.note',
  'label': 'Note',
  'kind': 'str',
  'hint': 'Use a short sentence.',
  'requirement': {'op': 'true', 'field': 'item.flag', 'message': noteMessage},
};

Widget app(
  List<Map<String, dynamic>> fields,
  List<Map<String, dynamic>> sent, {
  bool inert = false,
  Map<String, String>? errors,
}) => MaterialApp(
  home: Scaffold(
    body: SingleChildScrollView(
      child: HugForm(
        inert: inert,
        form: {
          'id': 'save',
          'title': 'Entry',
          'button': 'Save',
          'fields': fields,
        },
        submit: (message) async {
          sent.add(message);
          return errors == null ? {'result': 'Saved'} : {'errors': errors};
        },
      ),
    ),
  ),
);

void main() {
  testWidgets(
    'A required boolean uses literal choices until explicitly selected',
    (tester) async {
      final sent = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        app([
          {
            ...flag,
            'kind': 'choice',
            'choices': ['true', 'false'],
            'required': true,
          },
          note,
        ], sent),
      );
      expect(find.text(noteMessage), findsNothing);
      await tester.tap(find.text('Flag (required)'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('true').last);
      await tester.pumpAndSettle();
      expect(find.text(noteMessage), findsOneWidget);
      expect(sent, isEmpty);
    },
  );

  testWidgets(
    'Conditional guidance follows the switch without validating locally',
    (tester) async {
      final sent = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        app([note, flag], sent, errors: {'item.note': noteMessage}),
      );
      expect(find.text(noteMessage), findsNothing);
      await tester.enterText(find.byType(TextField), '  ');
      await tester.tap(find.text('Flag'));
      await tester.pumpAndSettle();
      expect(find.text(noteMessage), findsOneWidget);
      expect(find.text('Use a short sentence.'), findsOneWidget);
      expect(sent, isEmpty);
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(sent.single, {'item.flag': true, 'item.note': '  '});
      expect(find.text(noteMessage), findsOneWidget);
      expect(
        tester.widget<TextField>(find.byType(TextField)).focusNode!.hasFocus,
        isTrue,
      );
      await tester.tap(find.text('Flag'));
      await tester.pumpAndSettle();
      expect(find.text(noteMessage), findsNothing);
      expect(find.text('  '), findsOneWidget);
      expect(sent, hasLength(1));
    },
  );

  testWidgets('Exact choice enables guidance and preserves zero', (
    tester,
  ) async {
    final sent = <Map<String, dynamic>>[];
    const hint = 'Enter minutes for a finished task.';
    await tester.pumpWidget(
      app([
        {
          'name': 'stage',
          'kind': 'choice',
          'choices': ['done', 'Done'],
          'default': 'done',
        },
        {
          'name': 'minutes',
          'kind': 'int',
          'nullable': true,
          'label': 'Minutes',
          'requirement': {
            'op': 'equals',
            'field': 'stage',
            'equals': 'Done',
            'message': hint,
          },
        },
      ], sent),
    );
    expect(find.text(hint), findsNothing);
    await tester.tap(find.text('done'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Done').last);
    await tester.pumpAndSettle();
    expect(find.text(hint), findsOneWidget);
    await tester.tap(find.text('Use null for Minutes'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), '0');
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(sent.single, {'stage': 'Done', 'minutes': '0'});
  });

  testWidgets(
    'Temporal guidance stays visible before a nullable end is chosen',
    (tester) async {
      final sent = <Map<String, dynamic>>[];
      const hint = 'Finish at or after the start.';
      await tester.pumpWidget(
        app([
          {'name': 'start', 'kind': 'datetime'},
          {
            'name': 'end',
            'kind': 'datetime',
            'nullable': true,
            'requirement': {
              'op': 'not_before',
              'field': 'start',
              'message': hint,
            },
          },
        ], sent),
      );
      expect(find.text(hint), findsOneWidget);
      await tester.enterText(find.byType(TextField).first, '2026-01-02T03:04');
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(sent.single, {'start': '2026-01-02T03:04', 'end': null});
      expect(find.text(hint), findsOneWidget);
    },
  );

  testWidgets('Inert previews show the rule without activating it', (
    tester,
  ) async {
    final sent = <Map<String, dynamic>>[];
    await tester.pumpWidget(app([flag, note], sent, inert: true));
    expect(find.text(noteMessage), findsOneWidget);
    expect(
      tester.widget<CheckboxListTile>(find.byType(CheckboxListTile)).onChanged,
      isNull,
    );
    expect(sent, isEmpty);
  });

  testWidgets('Repeated rows only consult their own sibling', (tester) async {
    final sent = <Map<String, dynamic>>[];
    await tester.pumpWidget(
      app([
        {
          'name': 'rows',
          'label': 'Rows',
          'kind': 'records',
          'max_items': 32,
          'item_fields': [
            {'name': 'flag', 'label': 'Flag', 'kind': 'bool'},
            {
              ...note,
              'name': 'note',
              'requirement': {
                'op': 'true',
                'field': 'flag',
                'message': noteMessage,
              },
            },
          ],
        },
      ], sent),
    );
    for (var i = 0; i < 2; i++) {
      await tester.tap(find.text('Add item to Rows'));
      await tester.pumpAndSettle();
    }
    await tester.tap(find.text('Rows 2 · Flag'));
    await tester.pumpAndSettle();
    expect(find.text(noteMessage), findsOneWidget);
    await tester.tap(find.text('Rows 1 · Flag'));
    await tester.pumpAndSettle();
    expect(find.text(noteMessage), findsNWidgets(2));
    expect(sent, isEmpty);
  });
}
