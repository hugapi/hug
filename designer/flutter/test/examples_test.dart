import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:hug_studio_flutter/examples.dart';
import 'package:hug_studio_flutter/projection.dart';

void main() {
  testWidgets(
    'Values load only on request and execution requires independent consent',
    (tester) async {
      final requests = <Data>[];
      final values = <String, dynamic>{
        'inputs': {'weight': 10},
        'expectation': {'kind': 'returns', 'value': 45},
      };
      Future<Data> call(Data request) async {
        requests.add(request);
        if (request['op'] == 'examplepreview') return values;
        if (request['trust'] == true)
          return {
            'passed': false,
            'observed': {'kind': 'returns', 'value': 44},
          };
        return {
          ...values,
          'approval': 'once',
          'review': 'Calling Python can have effects.',
        };
      }

      await tester.pumpWidget(
        MaterialApp(
          home: Examples(call, 3, {
            'revision': 'v',
            'name': 'shipping',
            'example_editable': true,
            'fields': [
              {'name': 'weight'},
            ],
            'examples': [
              <String, dynamic>{
                'id': 'digest',
                'name': 'International',
                'source': 'decorator',
                'expectation': 'returns',
              },
            ],
          }),
        ),
      );
      Future<void> tap(String label) async {
        await tester.tap(find.text(label));
        await tester.pumpAndSettle();
      }

      expect(requests, isEmpty);
      await tap('Load');
      expect(requests.single, {
        'op': 'examplepreview',
        'target': 3,
        'revision': 'v',
        'id': 'digest',
      });
      expect(find.textContaining('45'), findsOneWidget);
      await tap('Review test');
      await tap('Cancel');
      expect(requests.last.containsKey('trust'), isFalse);
      await tap('Review test');
      await tap('Show the permitted actual result');
      await tap('Trust and test once');
      expect(requests.last['approval'], 'once');
      expect(requests.last['show_result'], true);
      expect(find.textContaining('44'), findsOneWidget);
      expect(find.textContaining('45'), findsOneWidget);
      await tap('New regression from inputs');
      final inputs = tester
          .widgetList<TextFormField>(find.byType(TextFormField))
          .map((field) => field.initialValue);
      expect(inputs, contains('10'));
      expect(inputs, isNot(contains('44')));
      expect(find.text('Inputs only'), findsOneWidget);
      await tap('Cancel');
      expect(requests.length, 4);
    },
  );
  testWidgets(
    'Structured returns keep the draft and point to interface cases',
    (tester) async {
      final requests = <Data>[];
      await tester.pumpWidget(
        MaterialApp(
          home: Examples(
            (request) async {
              requests.add(request);
              return {};
            },
            3,
            {
              'file': 'app.py',
              'name': 'resize_sample',
              'fields': [
                {'name': 'width'},
              ],
              'example_editable': true,
            },
          ),
        ),
      );
      Future<void> tap(String text) async {
        await tester.tap(find.text(text).last);
        await tester.pumpAndSettle();
      }

      await tap('New example');
      await tap('Inputs only');
      await tap('Returns');
      final field = find.byKey(const ValueKey('Expected return'));
      final width = find.byKey(const ValueKey('width'));
      await tester.enterText(width, '[37]');
      await tap('Review example');
      expect(find.textContaining('Studio example inputs'), findsOneWidget);
      expect(requests, isEmpty);
      await tester.enterText(width, '37');
      for (final raw in ['["RGB",[37,53],[65,105,225]]', '{"width":37}']) {
        await tester.enterText(field, raw);
        await tap('Review example');
        expect(
          find.textContaining('hug example app.py:resize_sample --ui'),
          findsOneWidget,
        );
        expect(
          find.bySemanticsLabel(RegExp('Studio accepts only scalar returns')),
          findsOneWidget,
        );
        expect(
          tester
              .widget<EditableText>(
                find.descendant(of: field, matching: find.byType(EditableText)),
              )
              .controller
              .text,
          raw,
        );
        expect(requests, isEmpty);
      }
      for (final raw in ['[', '9007199254740992']) {
        await tester.enterText(field, raw);
        await tap('Review example');
        expect(find.textContaining('hug example'), findsNothing);
        expect(
          find.textContaining(raw == '[' ? 'valid JSON' : 'exact editor range'),
          findsOneWidget,
        );
        expect(requests, isEmpty);
      }
      await tester.enterText(field, '"RGB"');
      await tap('Review example');
      expect(requests.single['op'], 'examplechange');
      expect(requests.single['edit']['case']['expectation']['value'], 'RGB');
    },
  );
}
