import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/new_function.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

const _source = '''def total(
    *,
    amount: int,
) -> int:
    raise NotImplementedError
''';
const _review = {
  'source': _source,
  'review': ['Implement the function before running it.'],
  'digest': 'fresh-review',
  'body_line': 5,
};

const _total = {
  'path': 'actions.py',
  'name': 'total',
  'result': 'int',
  'fields': [
    {
      'name': 'amount',
      'kind': 'int',
      'nullable': false,
      'initial': {'kind': 'required'},
    },
  ],
};

Finder _field(String label) => find.byWidgetPredicate(
  (widget) => widget is TextField && widget.decoration?.labelText == label,
);

Future<void> _tap(WidgetTester t, String text) async {
  final action = find.text(text).last;
  await t.ensureVisible(action);
  await t.pumpAndSettle();
  await t.tap(action);
  await t.pumpAndSettle();
}

Future<void> _open(
  WidgetTester t,
  Future<void> Function(BuildContext) open,
) async {
  await t.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: Builder(
          builder: (context) => TextButton(
            onPressed: () => open(context),
            child: const Text('Start'),
          ),
        ),
      ),
    ),
  );
  await _tap(t, 'Start');
}

void main() {
  testWidgets('Sketch a typed result, then review a fresh stub before saving', (
    t,
  ) async {
    final calls = <Data>[];
    Data? draft;
    final savedSignatures = <Data>[];
    int? saved;
    Future<Data> request(Data data) async {
      calls.add(data);
      if (data['op'] == 'sketch_signature') return {'valid': true};
      if (data['mode'] == 'save') return {'target': 3};
      return _review;
    }

    await _open(t, (context) async {
      draft = await sketchSignature(context, request);
    });
    expect(_field('New Python file'), findsNothing);
    await t.enterText(_field('Function name'), 'total');
    await _tap(t, 'Return type');
    await _tap(t, 'int');
    await t.enterText(_field('Input 1 name'), 'amount');
    await _tap(t, 'Input 1 type');
    await _tap(t, 'int');
    expect(calls, isEmpty);
    await _tap(t, 'Add to sketch');
    expect(draft, _total);
    expect(calls.single, {'op': 'sketch_signature', 'signature': _total});
    expect(find.text('Save function'), findsNothing);

    await _open(t, (context) async {
      saved = await newFunction(
        context,
        request,
        initial: draft,
        fromSketch: true,
        onSavedSignature: savedSignatures.add,
      );
    });
    expect(find.text('total'), findsOneWidget);
    expect(find.text('amount'), findsOneWidget);
    expect(calls, hasLength(1));
    await t.enterText(_field('New Python file'), 'invoice.py');
    await _tap(t, 'Review Python');
    final approved = {..._total, 'path': 'invoice.py'};
    expect(calls[1], {'op': 'stub', 'mode': 'review', 'signature': approved});
    expect(find.text(_source), findsOneWidget);
    expect(
      t
          .widget<FilledButton>(
            find.widgetWithText(FilledButton, 'Save function'),
          )
          .onPressed,
      isNull,
    );
    await _tap(t, 'I reviewed the Python and will implement the function.');
    expect(savedSignatures, isEmpty);
    await _tap(t, 'Save function');
    expect(savedSignatures, [approved]);
    expect(draft, _total);
    expect(calls.last, {
      ...calls[1],
      'mode': 'save',
      'digest': 'fresh-review',
      'acknowledged': true,
    });
    await _tap(t, 'Python location');
    expect(saved, 3);
  });

  testWidgets(
    'Editing preserves exact defaults, choices and the original sketch',
    (t) async {
      await t.binding.setSurfaceSize(const Size(360, 700));
      addTearDown(() => t.binding.setSurfaceSize(null));
      const draft = {
        'path': 'quotes.py',
        'name': 'quote',
        'fields': [
          {
            'name': 'zone',
            'kind': 'str',
            'choices': ['East', 'West'],
            'nullable': false,
            'initial': {'kind': 'value', 'value': 'West'},
          },
          {
            'name': 'express',
            'kind': 'bool',
            'nullable': false,
            'initial': {'kind': 'value', 'value': 'true'},
          },
          {
            'name': 'notes',
            'kind': 'str',
            'nullable': false,
            'initial': {'kind': 'value', 'value': ''},
          },
          {
            'name': 'amount',
            'kind': 'int',
            'nullable': false,
            'initial': {'kind': 'value', 'value': '9007199254740993'},
          },
        ],
      };
      final calls = <Data>[];
      Data? updated;
      await _open(t, (context) async {
        updated = await sketchSignature(context, (request) async {
          calls.add(request);
          if (calls.length == 1)
            throw const FormatException('Choose another function name.');
          return {'valid': true};
        }, initial: draft);
      });
      expect(find.text('East\nWest'), findsOneWidget);
      await _tap(t, 'Update sketch');
      expect(find.text('Choose another function name.'), findsOneWidget);
      expect(find.text('9007199254740993'), findsOneWidget);
      expect(updated, isNull);
      expect(calls.single['signature'], draft);
      expect(_field('New Python file'), findsNothing);
      await t.enterText(_field('Function name'), 'quote_again');
      await _tap(t, 'Update sketch');
      expect(updated, {...draft, 'name': 'quote_again'});
      expect(calls.first['signature'], draft);
      expect(
        calls.every(
          (c) => c['op'] == 'sketch_signature' && !c.containsKey('mode'),
        ),
        isTrue,
      );
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'Invalid validation response cannot commit a draft and cancellation leaves it untouched',
    (t) async {
      final pending = Completer<Data>();
      final results = <Data?>[];
      var calls = 0;
      await _open(t, (context) async {
        results.add(
          await sketchSignature(context, (data) async {
            calls++;
            return pending.future;
          }, initial: _total),
        );
      });
      await t.enterText(_field('Function name'), 'adjust');
      await t.tap(find.text('Update sketch'));
      await t.pump();
      await t.binding.handlePopRoute();
      await t.tap(find.text('Update sketch'));
      await t.pump();
      expect(calls, 1);
      expect(results, isEmpty);
      pending.complete(_review);
      await t.pumpAndSettle();
      expect(
        find.text('Could not verify the sketched inputs.'),
        findsOneWidget,
      );
      expect(find.text('Save function'), findsNothing);
      await _tap(t, 'Cancel');
      expect(results, [null]);
      expect(_total['name'], 'total');
    },
  );
}
