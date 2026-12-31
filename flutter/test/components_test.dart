import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/components.dart';
import 'package:material_ui/material_ui.dart';

Projection node(
  String kind,
  String label, {
  int binding = 0,
  List<String> keys = const [],
  List<Projection> children = const [],
}) => {
  'kind': kind,
  'key': kind == 'button'
      ? label == '='
            ? 'equals'
            : 'go'
      : null,
  'enabled': kind == 'button',
  'binding': binding,
  'shortcuts': keys,
  'label': label,
  'props': <String, dynamic>{},
  'style': <String, dynamic>{
    'padding': 0,
    'gap': 0,
    'radius': 0,
    'bold': false,
  },
  'children': children,
};
Projection root(String session, Projection tree, [int revision = 0]) => {
  'session': session,
  'version': 1,
  'revision': revision,
  'tree': tree,
};
Widget host(Projection model, Future<Projection> Function(Projection) call) =>
    MaterialApp(
      home: Scaffold(
        body: HugView(root: model, request: call),
      ),
    );

void main() {
  for (final replace in [true, false]) {
    testWidgets('queue requires unchanged binding, replace=$replace', (
      t,
    ) async {
      final calls = <Projection>[];
      final first = Completer<Projection>();
      Projection button(int revision) => root(
        'one',
        node('button', 'Review', binding: replace ? revision : 0),
        revision,
      );
      await t.pumpWidget(
        host(button(0), (event) async {
          if (event['action'] == 'dispose') return {};
          calls.add(event);
          return calls.length == 1 ? first.future : {'root': button(2)};
        }),
      );
      await t.tap(find.text('Review'));
      await t.tap(find.text('Review'));
      await t.pump();
      expect(calls.length, 1);
      first.complete({'root': button(1)});
      await t.pumpAndSettle();
      expect(calls.length, replace ? 1 : 2);
      expect(calls.last['revision'], replace ? 0 : 1);
    });
  }
  testWidgets(
    'focused Enter activates the focused button, swapping sessions releases old state',
    (t) async {
      final events = <Projection>[];
      Future<Projection> call(Projection event) async {
        events.add(event);
        return {'root': root('first', node('display', 'Done'), 1)};
      }

      await t.pumpWidget(
        host(
          root(
            'first',
            node(
              'column',
              '',
              children: [
                node('button', 'Clear'),
                node('button', '=', keys: ['Enter']),
              ],
            ),
          ),
          call,
        ),
      );
      await t.pumpAndSettle();
      await t.sendKeyEvent(LogicalKeyboardKey.tab);
      await t.pumpAndSettle();
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(events.single['id'], 'go');
      await t.pumpWidget(
        host(
          root('second', node('clock', '')..['props'] = {'elapsed': 0}),
          call,
        ),
      );
      expect(events.last, {'action': 'dispose', 'session': 'first'});
      await t.pump(const Duration(seconds: 1));
      await t.pumpWidget(const SizedBox.shrink());
      expect(events.last, {'action': 'dispose', 'session': 'second'});
    },
  );
}
