import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  for (final compiled in [false, true]) {
    testWidgets(
      'Review ${compiled ? "compiled" : "source"} function before opening',
      (tester) async {
        tester.view.devicePixelRatio = 1;
        tester.view.physicalSize = const Size(360, 700);
        addTearDown(tester.view.reset);
        final name = compiled ? 'sqrt' : 'isleap';
        final field = compiled ? 'x' : 'year';
        final type = compiled ? 'float' : 'int';
        final package = compiled ? 'math' : 'calendar';
        final path = '$package.$name';
        final messages = <Data>[];
        Future<Data> request(Data msg) async {
          messages.add(msg);
          final inspect = compiled && msg['action'] == 'browse';
          switch (msg['action']) {
            case 'open':
              return {
                'project': {
                  'module': package,
                  'library': 'stdlib',
                  'compiled': compiled,
                  'callables': [
                    if (!compiled)
                      {
                        'name': name,
                        'signature': '(year)',
                        'evidence': 'source',
                      },
                  ],
                },
              };
            case 'inspect':
            case 'browse':
              if (msg['action'] == 'inspect') {
                expect(msg, {
                  'action': 'inspect',
                  'review': 'initial',
                  'trusted': true,
                });
              } else {
                expect(msg['module'], path);
              }
              return {
                'project': {
                  'module': path,
                  'library': 'stdlib',
                  'function': {
                    'origin': path,
                    'ticket': inspect ? 'initial' : 'latest',
                    'inspect': inspect,
                    'inspected': compiled && !inspect,
                    'evidence': 'source',
                    'suggestions': [],
                    'fields': [
                      if (!inspect)
                        {
                          'name': field,
                          'required': true,
                          'binding': 'positional_only',
                        },
                    ],
                  },
                },
              };
            case 'activate':
              expect(msg, {
                'action': 'activate',
                'review': 'latest',
                'trusted': true,
                'types': {field: type},
              });
              return {
                'root': {'kind': 'text', 'text': 'Ready'},
              };
            default:
              throw StateError('unexpected $msg');
          }
        }

        Future<void> press(String text) async {
          final finder = find.text(text);
          await tester.ensureVisible(finder);
          await tester.tap(finder);
          await tester.pumpAndSettle();
        }

        await tester.pumpWidget(Application(request: request));
        await tester.pumpAndSettle();
        if (compiled) {
          await tester.enterText(find.byType(TextField), name);
          await tester.pumpAndSettle();
          await tester.testTextInput.receiveAction(TextInputAction.search);
          await tester.pumpAndSettle();
          await press('Review inspection');
          await press('Trust and inspect');
        } else {
          await press('isleap(year)');
        }
        expect(
          tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
          isNull,
        );
        await press(type);
        await press('Review form');
        await press('Cancel');
        expect(messages.where((msg) => msg['action'] == 'activate'), isEmpty);
        await press('Review form');
        await press('Trust and open');
        expect(find.text('Ready'), findsOneWidget);
      },
    );
  }
}
