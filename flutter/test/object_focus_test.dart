import 'dart:ui' show SemanticsAction;

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets(
    'the first focused method field accepts an immediate semantic edit',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(1200, 680));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      const item = {'token': 'one', 'type': 'list', 'label': 'result_1'};
      Future<Data> request(Data message) async {
        if (message['action'] == 'open') {
          return {
            'explorer': <String, dynamic>{'workspace': true, 'modules': []},
          };
        }
        final command = message['request'] as Data;
        return {
          'ok': true,
          'objects': [item],
          if (command['op'] == 'inspect')
            'result': <String, dynamic>{
              ...item,
              'members': ['index'],
              'preview': <String, dynamic>{'kind': 'text', 'text': '[a, b, c]'},
            },
          if (command['op'] == 'describe')
            'description': <String, dynamic>{
              'signature': '(value, start=0, stop=3, /)',
              'doc': 'Return first index of value.',
              'parameters': <Data>[
                for (final name in ['value', 'start', 'stop'])
                  {
                    'name': name,
                    'kind': 'POSITIONAL_ONLY',
                    'control': 'auto',
                    'required': name == 'value',
                  },
              ],
            },
        };
      }

      await tester.pumpWidget(Application(request: request));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Objects').last);
      await tester.pumpAndSettle();
      await tester.tap(find.text('result_1'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('index'));
      // Tap on the first frame, then edit as soon as focus is reported.
      // Settling the reveal first would hide the lost accessibility action.
      await tester.pump();
      final field = find.byWidgetPredicate(
        (widget) =>
            widget is TextField && widget.decoration?.labelText == 'value',
      );
      final node = find.semantics.byLabel('value').evaluate().single;
      node.owner!.performAction(node.id, SemanticsAction.tap);
      await tester.pump();
      expect(tester.widget<TextField>(field).focusNode!.hasFocus, isTrue);
      node.owner!.performAction(node.id, SemanticsAction.setText, 'b');
      await tester.pumpAndSettle();
      expect(tester.widget<TextField>(field).controller!.text, 'b');
    },
  );
}
