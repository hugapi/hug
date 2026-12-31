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
    'flex': 1,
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

Projection taskForm() => node('form', '')
  ..addAll({
    'key': 'add',
    'enabled': true,
    'props': <String, dynamic>{
      'id': 'add',
      'title': 'Add',
      'button': 'Save',
      'fields': [
        <String, dynamic>{
          'name': 'task',
          'label': 'Task',
          'kind': 'str',
          'required': true,
        },
      ],
      'clear_on_success': ['task'],
      'focus_on_success': 'task',
    },
  });

void main() {
  for (final layout in ['row', 'grid']) {
    testWidgets('draft follows a form moving in a $layout', (t) async {
      Projection view(int revision, String session) {
        final items = [
          if (revision > 0) node('display', 'New'),
          node('button', 'Move'),
          taskForm(),
        ];
        final group = node(layout, '', children: items)
          ..['props'] = <String, dynamic>{'columns': 2};
        return root(session, group, revision)..['version'] = 2;
      }

      Future<Projection> request(Projection event) async =>
          event['action'] == 'dispose' ? {} : {'root': view(1, 'a')};
      await t.pumpWidget(host(view(0, 'a'), request));
      await t.enterText(find.byType(TextField), 'Walk dog');
      await t.tap(find.text('Move'));
      await t.pumpAndSettle();
      expect(find.text('New'), findsOneWidget);
      expect(find.text('Walk dog'), findsOneWidget);
      await t.pumpWidget(host(view(0, 'b'), request));
      await t.pumpAndSettle();
      expect(find.text('Walk dog'), findsNothing);
    });
  }
  testWidgets('rejected submission leaves draft available', (t) async {
    var attempts = 0;
    await t.pumpWidget(
      host(root('a', taskForm())..['version'] = 2, (event) async {
        attempts++;
        return {'denied': true};
      }),
    );
    await t.enterText(find.byType(TextField), 'Walk dog');
    await t.tap(find.text('Save'));
    await t.pumpAndSettle();
    expect(find.text('Walk dog'), findsOneWidget);
    expect(find.textContaining('Copy your draft'), findsWidgets);
    expect(attempts, 1);
  });

  testWidgets('narrow form preserves drafts, corrects and clears on save', (
    t,
  ) async {
    t.view.physicalSize = const Size(390, 840);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.resetPhysicalSize);
    addTearDown(t.view.resetDevicePixelRatio);
    final events = <Projection>[];
    Projection tree(int revision) {
      final form = taskForm();
      final box = node('checkbox', 'Cat')
        ..addAll({
          'key': 'cat',
          'enabled': true,
          'props': <String, dynamic>{'checked': revision > 0},
        });
      return root('home', node('column', '', children: [form, box]), revision)
        ..['version'] = 2;
    }

    Future<Projection> request(Projection event) async {
      if (event['action'] == 'dispose') return {};
      events.add(event);
      return {
        'root': tree(events.length),
        if (event['id'] == 'add')
          'form': events.length == 2
              ? <String, dynamic>{
                  'errors': {'task': 'Try again'},
                }
              : <String, dynamic>{'result': 'Saved'},
      };
    }

    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: MediaQuery(
            data: const MediaQueryData(
              size: Size(390, 840),
              textScaler: TextScaler.linear(2),
            ),
            child: HugView(root: tree(0), request: request),
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
    await t.enterText(find.byType(TextField), 'Walk dog');
    expect(events, isEmpty);
    await t.ensureVisible(find.text('Cat'));
    await t.tap(find.text('Cat'));
    await t.pumpAndSettle();
    expect(events.single['payload'], {'checked': true});
    expect(find.text('Walk dog'), findsOneWidget);
    await t.ensureVisible(find.text('Save'));
    await t.tap(find.text('Save'));
    await t.pumpAndSettle();
    expect(find.text('Try again'), findsOneWidget);
    expect(find.text('Walk dog'), findsOneWidget);
    await t.enterText(find.byType(TextField), 'Walk dogs');
    await t.ensureVisible(find.text('Save'));
    await t.tap(find.text('Save'));
    await t.pumpAndSettle();
    expect(events.last['payload'], {'task': 'Walk dogs'});
    expect(find.text('Walk dogs'), findsNothing);
    expect(find.text('Saved'), findsOneWidget);
  });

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
