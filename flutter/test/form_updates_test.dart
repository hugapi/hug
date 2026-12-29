import 'dart:async';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

typedef Data = Map<String, dynamic>;

Widget page(
  List<Data> fields,
  Future<Data> Function(Data) submit, {
  Data options = const {},
  Brightness brightness = Brightness.light,
  double scale = 1,
  bool inert = false,
  bool autofocusFirst = false,
}) => MaterialApp(
  theme: hugTheme(brightness),
  home: Scaffold(
    body: MediaQuery(
      data: MediaQueryData(textScaler: TextScaler.linear(scale)),
      child: SingleChildScrollView(
        child: Card(
          child: Padding(
            padding: const EdgeInsets.all(18),
            child: HugForm(
              inert: inert,
              autofocusFirst: autofocusFirst,
              form: {
                'id': 'tool',
                'title': 'Activity',
                'button': 'Save',
                'fields': fields,
                ...options,
              },
              submit: submit,
            ),
          ),
        ),
      ),
    ),
  ),
);

const notes = {'name': 'notes', 'kind': 'str', 'label': 'Notes'};
const item = {'name': 'item', 'kind': 'str', 'label': 'Item'};

void main() {
  final inputs = find.byType(TextField);
  TextField field(WidgetTester tester, int index) =>
      tester.widget<TextField>(inputs.at(index));

  testWidgets('a single list editor exposes its own label and typed value', (
    tester,
  ) async {
    await tester.pumpWidget(
      page([
        {
          'name': 'colors',
          'label': 'Colors',
          'kind': 'strings',
          'max_items': 3,
        },
      ], (_) async => {'result': 'Saved'}),
    );
    await tester.tap(find.text('Add item to Colors'));
    await tester.pumpAndSettle();
    await tester.enterText(inputs, 'red');
    await tester.pumpAndSettle();
    final editor = tester.getSemantics(inputs);
    expect(editor.label, 'Colors 1');
    expect(editor.value, 'red');
  });

  testWidgets('the submit key target can revisit the end of a long result', (
    tester,
  ) async {
    var calls = 0;
    final output = List.generate(80, (n) => 'Line $n').join('\n');
    await tester.pumpWidget(
      page([], (_) async {
        calls++;
        return {'result': output};
      }, options: {'initial_action': true}),
    );
    await tester.pumpAndSettle();
    final action = tester
        .widget<FilledButton>(find.byType(FilledButton))
        .focusNode!;
    expect(action.hasFocus, isTrue);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    final position = tester
        .state<ScrollableState>(find.byType(Scrollable))
        .position;
    expect(position.maxScrollExtent, greaterThan(600));
    position.jumpTo(0);
    await tester.pumpAndSettle();
    expect(action.hasFocus, isTrue);
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.end);
    await tester.pumpAndSettle();
    expect(tester.getBottomLeft(find.text(output)).dy, lessThanOrEqualTo(600));
    await tester.sendKeyEvent(LogicalKeyboardKey.home);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(tester.getTopLeft(find.text('Save')).dy, greaterThanOrEqualTo(0));
    expect(action.hasFocus, isTrue);
    expect(calls, 1);
  }, skip: kIsWeb);

  testWidgets('label and order edits retain focus, selection and validation', (
    tester,
  ) async {
    Future<Data> submit(Data _) async => {
      'errors': {'notes': 'Add a reference.', 'item': 'Required.'},
    };
    await tester.pumpWidget(page([notes, item], submit));
    await tester.enterText(inputs.first, '007');
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    final before = field(tester, 0);
    const selected = TextSelection(baseOffset: 0, extentOffset: 2);
    before.controller!.selection = selected;
    await tester.pumpWidget(
      page([
        item,
        {...notes, 'label': 'Reference'},
      ], submit),
    );
    await tester.pumpAndSettle();
    final after = field(tester, 1);
    expect(after.controller, same(before.controller));
    expect(after.controller!.selection, selected);
    expect(after.focusNode!.hasFocus, isTrue);
    expect(after.decoration!.labelText, 'Reference');
    expect(find.text('Add a reference.'), findsOneWidget);
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(field(tester, 0).focusNode!.hasFocus, isTrue);
  });

  testWidgets(
    'a schema edit during a save blocks replay and drops old fields',
    (tester) async {
      final pending = Completer<Data>();
      final sent = <Data>[];
      Future<Data> submit(Data values) async {
        sent.add(values);
        return sent.length == 1 ? pending.future : {'result': 'Saved'};
      }

      await tester.pumpWidget(page([notes, item], submit));
      await tester.enterText(inputs.first, 'keep');
      await tester.enterText(inputs.last, 'old');
      await tester.tap(find.text('Save'));
      await tester.pumpWidget(
        page([
          notes,
          {'name': 'count', 'kind': 'int', 'default': 0},
        ], submit),
      );
      expect(
        tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
        isNull,
      );
      pending.complete({'result': 'stale'});
      await tester.pumpAndSettle();
      expect(find.text('stale'), findsNothing);
      expect(find.textContaining('Check the outcome'), findsOneWidget);
      expect(sent, hasLength(1));
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(sent.last, {'notes': 'keep', 'count': '0'});
    },
  );

  testWidgets(
    'multiline drafts and selectable preformatted results preserve text',
    (tester) async {
      const raw = '001\t"quoted"\n002\t03\n';
      const settings = {
        'result_label': 'Converted',
        'result_hint': 'Select the rows to copy.',
        'wrap_result': false,
      };
      final sent = <Data>[];
      await tester.pumpWidget(
        page(
          [
            {...notes, 'rows': 4},
          ],
          (values) async {
            sent.add(values);
            return {'result': values['notes']};
          },
          options: settings,
        ),
      );
      expect(field(tester, 0).maxLines, 4);
      expect(field(tester, 0).keyboardType, TextInputType.multiline);
      await tester.enterText(inputs, raw);
      expect(sent, isEmpty);
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(sent.single['notes'], raw);
      expect(find.text('Converted'), findsOneWidget);
      expect(find.text('Select the rows to copy.'), findsOneWidget);
      final result = tester.widget<SelectableText>(find.byType(SelectableText));
      expect(result.data, raw);
      expect(result.style!.fontFamily, 'monospace');
    },
  );

  testWidgets(
    'explicit initial focus respects nullable controls and inert previews',
    (tester) async {
      Future<Data> reject(Data _) async => fail('Unexpected invocation');
      const fields = [
        {...notes, 'nullable': true},
      ];
      await tester.pumpWidget(page(fields, reject, autofocusFirst: true));
      await tester.pumpAndSettle();
      final check = find.byType(CheckboxListTile);
      expect(
        tester.widget<CheckboxListTile>(check).focusNode!.hasFocus,
        isTrue,
      );
      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(
        page(fields, reject, autofocusFirst: true, inert: true),
      );
      await tester.pumpAndSettle();
      expect(
        tester.widget<CheckboxListTile>(check).focusNode!.hasFocus,
        isFalse,
      );
      expect(
        tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
        isNull,
      );
    },
  );

  testWidgets('whitespace choices are readable and preserve raw input', (
    tester,
  ) async {
    final sent = <Data>[];
    await tester.pumpWidget(
      page(
        [
          {
            'name': 'mode',
            'kind': 'choice',
            'choices': ['', ' ', '(empty)', '\t', '(space)'],
            'default': '',
          },
        ],
        (values) async {
          sent.add(values);
          return {'result': 'Saved'};
        },
      ),
    );
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(sent.single['mode'], '');
    await tester.tap(find.text('(empty) 2').last);
    await tester.pumpAndSettle();
    expect(find.text(r'(\t)'), findsWidgets);
    await tester.tap(find.text('(space) 2').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(sent.last['mode'], ' ');
  });

  for (final mode in Brightness.values) {
    testWidgets('narrow $mode form has labeled, touchable controls at 2x', (
      tester,
    ) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(320, 1200);
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        page(
          [
            {...notes, 'required': true, 'hint': 'Include the packaging.'},
            {'name': 'important', 'kind': 'bool', 'label': 'Important'},
          ],
          (_) async => {'error': 'Access denied.'},
          brightness: mode,
          scale: 2,
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(
        tester.getSize(find.byType(FilledButton)).height,
        greaterThanOrEqualTo(48),
      );
      expect(find.bySemanticsLabel(RegExp('Notes')), findsOneWidget);
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(find.text('Access denied.'), findsOneWidget);
      await expectLater(tester, meetsGuideline(textContrastGuideline));
    });
  }
}
