import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/new_function.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

const _source = '''def post(
    *,
    message: str,
    notes: str = "",
) -> int:
    raise NotImplementedError
''';
const _review = {
  'source': _source,
  'review': ['Implement the function before running it.'],
  'digest': 'one',
  'body_line': 6,
};
const _ack = 'I reviewed the Python and will implement the function.';

Finder _field(String label) => find.byWidgetPredicate(
  (widget) => widget is TextField && widget.decoration?.labelText == label,
);

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _pick(WidgetTester tester, String label, String choice) async {
  await _tap(tester, find.text(label));
  await _tap(tester, find.text(choice).last);
}

Future<void> _open(WidgetTester tester, Request call, List<int?> saved) async {
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: Builder(
          builder: (context) => TextButton(
            onPressed: () async => saved.add(await newFunction(context, call)),
            child: const Text('Start'),
          ),
        ),
      ),
    ),
  );
  await _tap(tester, find.text('Start'));
  expect(find.text('New function'), findsOneWidget);
  expect(
    tester
        .widget<EditableText>(
          find.descendant(
            of: _field('Function name'),
            matching: find.byType(EditableText),
          ),
        )
        .focusNode
        .hasFocus,
    isTrue,
  );
}

void main() {
  testWidgets('Incomplete review never offers a save', (tester) async {
    final done = <int?>[];
    await _open(tester, (data) async => {..._review, 'digest': ''}, done);
    await _tap(tester, find.text('Review Python'));
    expect(find.text('Could not verify the proposed Python.'), findsOneWidget);
    expect(find.text('Save function'), findsNothing);
    await _tap(tester, find.text('Cancel'));
    expect(done, [null]);
  });

  testWidgets('Empty optional text survives explicit Python review and save', (
    tester,
  ) async {
    final requests = <Data>[];
    final done = <int?>[];
    await _open(tester, (data) async {
      requests.add(data);
      return data['mode'] == 'review' ? _review : {'target': 0, 'body_line': 6};
    }, done);
    await tester.enterText(_field('New Python file'), 'messages.py');
    await tester.enterText(_field('Function name'), 'post');
    await _pick(tester, 'Return type', 'int');
    await tester.enterText(_field('Input 1 name'), 'message');
    await _tap(tester, find.text('Add input'));
    expect(
      tester.widget<TextField>(_field('Input 2 name')).focusNode!.hasFocus,
      isTrue,
    );
    await tester.enterText(_field('Input 2 name'), 'notes');
    await _tap(tester, find.text('Optional input 2'));
    expect(find.text('Leave blank to use an empty string.'), findsOneWidget);
    expect(requests, isEmpty);
    await _tap(tester, find.text('Review Python'));
    expect(requests.single, {
      'op': 'stub',
      'mode': 'review',
      'signature': {
        'path': 'messages.py',
        'name': 'post',
        'result': 'int',
        'fields': [
          {
            'name': 'message',
            'kind': 'str',
            'nullable': false,
            'initial': {'kind': 'required'},
          },
          {
            'name': 'notes',
            'kind': 'str',
            'nullable': false,
            'initial': {'kind': 'value', 'value': ''},
          },
        ],
      },
    });
    expect(find.text('Review messages.py'), findsOneWidget);
    expect(find.text(_source), findsOneWidget);
    expect(
      find.text('Implement the function before running it.'),
      findsOneWidget,
    );
    expect(
      tester
          .widget<FilledButton>(
            find.widgetWithText(FilledButton, 'Save function'),
          )
          .onPressed,
      isNull,
    );
    await _tap(tester, find.text(_ack));
    expect(requests.length, 1);
    await _tap(tester, find.text('Save function'));
    expect(requests.last, {
      ...requests.first,
      'mode': 'save',
      'digest': 'one',
      'acknowledged': true,
    });
    expect(find.textContaining('messages.py at line 6'), findsOneWidget);
    expect(find.textContaining('raise NotImplementedError'), findsOneWidget);
    await _tap(tester, find.text('Open form'));
    expect(done, [0]);
    expect(requests.length, 2);
  });

  testWidgets(
    'Editing and stale save require a new review without losing input',
    (tester) async {
      final requests = <Data>[];
      final done = <int?>[];
      await _open(tester, (data) async {
        requests.add(data);
        if (data['mode'] == 'save')
          throw const FormatException('Choose an unused file.');
        return {..._review, 'digest': 'review-${requests.length}'};
      }, done);
      await tester.enterText(_field('Function name'), 'quote');
      await tester.enterText(_field('Input 1 name'), 'amount');
      await _pick(tester, 'Input 1 type', 'int');
      await _tap(tester, find.text('Optional input 1'));
      await tester.enterText(_field('Input 1 default'), '9007199254740993');
      await _tap(tester, find.text('Review Python'));
      await _tap(tester, find.text(_ack));
      await _tap(tester, find.text('Edit signature'));
      await tester.enterText(_field('Function name'), 'total');
      await _tap(tester, find.text('Review Python'));
      expect(
        tester.widget<CheckboxListTile>(find.byType(CheckboxListTile)).value,
        isFalse,
      );
      await _tap(tester, find.text(_ack));
      await _tap(tester, find.text('Save function'));
      expect(requests.last['digest'], 'review-2');
      expect(requests.last['signature']['name'], 'total');
      expect(
        requests.last['signature']['fields'][0]['initial']['value'],
        '9007199254740993',
      );
      expect(find.text('Choose an unused file.'), findsOneWidget);
      expect(find.text('9007199254740993'), findsOneWidget);
      expect(find.text('Save function'), findsNothing);
      await _tap(tester, find.text('Cancel'));
      expect(done, [null]);
      expect(requests.length, 3);
    },
  );

  testWidgets(
    'Choices and false remain distinct after removing an input on narrow screens',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(360, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final requests = <Data>[];
      final done = <int?>[];
      await _open(tester, (data) async {
        requests.add(data);
        throw const FormatException('Choose a different function name.');
      }, done);
      await tester.enterText(_field('Function name'), 'str');
      await _tap(tester, find.text('Add input'));
      await tester.enterText(_field('Input 2 name'), 'region');
      await _pick(tester, 'Input 2 type', 'Choices');
      await tester.enterText(_field('Input 2 choices'), 'North\nSouth');
      await _tap(tester, find.byTooltip('Remove input 1'));
      await _tap(tester, find.text('Add input'));
      await tester.enterText(_field('Input 2 name'), 'express');
      await _pick(tester, 'Input 2 type', 'bool');
      await _tap(tester, find.text('Optional input 2'));
      await _tap(tester, find.text('Review Python'));
      final fields = requests.single['signature']['fields'];
      expect(fields.first['choices'], ['North', 'South']);
      expect(fields.first['name'], 'region');
      expect(fields.last['initial'], {'kind': 'value', 'value': 'false'});
      expect(find.text('Choose a different function name.'), findsOneWidget);
      expect(find.text('North\nSouth'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('Do not dismiss or send another request while saving', (
    tester,
  ) async {
    final requests = <Data>[];
    final done = <int?>[];
    final pending = Completer<Data>();
    await _open(tester, (data) async {
      requests.add(data);
      if (data['mode'] == 'save') return pending.future;
      return _review;
    }, done);
    await tester.enterText(_field('Function name'), 'post');
    await tester.enterText(_field('Input 1 name'), 'message');
    await _tap(tester, find.text('Review Python'));
    await _tap(tester, find.text(_ack));
    await tester.tap(find.text('Save function'));
    await tester.pump();
    await tester.binding.handlePopRoute();
    await tester.tap(find.text('Save function'));
    await tester.pump();
    expect(done, isEmpty);
    expect(requests.length, 2);
    pending.complete({'target': 7, 'body_line': 6});
    await tester.pumpAndSettle();
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(done, [7]);
  });
}
