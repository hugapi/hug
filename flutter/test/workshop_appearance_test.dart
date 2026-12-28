import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/appearance.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  for (final mode in Brightness.values) {
    testWidgets(
      'Workshop control contrast and traversal at both widths in $mode',
      (tester) async {
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.reset);
        int writes = 0;
        tester.view.physicalSize = const Size(900, 1200);
        await tester.pumpWidget(
          MaterialApp(
            theme: hugTheme(mode),
            home: Scaffold(
              body: HugAppearance(
                layers: const [
                  {
                    'rules': {
                      'shared': {
                        'accent': '#FFC107',
                        'font': 'mono',
                        'radius': 16,
                        'interaction': 'strong',
                      },
                      'narrow': {'scale': 125, 'spacing': 32},
                    },
                  },
                ],
                child: SingleChildScrollView(
                  child: HugForm(
                    form: const {
                      'id': 'record',
                      'title': 'Workshop log',
                      'button': 'Record',
                      'fields': [
                        {
                          'name': 'task.title',
                          'kind': 'str',
                          'label': 'Job',
                          'required': true,
                        },
                        {
                          'name': 'task.station',
                          'kind': 'choice',
                          'label': 'Station',
                          'choices': ['Bench', 'Lathe'],
                          'default': 'Bench',
                        },
                      ],
                    },
                    autofocusFirst: true,
                    submit: (values) async {
                      writes++;
                      return {
                        'errors': {'task.title': 'Choose another title.'},
                      };
                    },
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextField), 'Replace belt');
        for (final width in [390.0, 900.0]) {
          tester.view.physicalSize = Size(width, 1200);
          await tester.pumpAndSettle();
          expect(
            tester
                .widget<InputDecorator>(find.byType(InputDecorator).first)
                .isFocused,
            isTrue,
          );
          expect(find.text('Replace belt'), findsOneWidget);
          final button = find.widgetWithText(FilledButton, 'Record');
          final theme = Theme.of(tester.element(button));
          expect(theme.textTheme.bodyLarge!.fontFamily, 'monospace');
          expect(theme.textTheme.bodyLarge!.fontSize, width < 600 ? 20 : 16);
          await expectLater(tester, meetsGuideline(textContrastGuideline));
        }
        for (int i = 0; i < 2; i++) {
          await tester.sendKeyEvent(LogicalKeyboardKey.tab);
          await tester.pumpAndSettle();
        }
        expect(writes, 0);
        await tester.sendKeyEvent(LogicalKeyboardKey.space);
        await tester.pumpAndSettle();
        expect(writes, 1);
        expect(find.text('Choose another title.'), findsOneWidget);
        expect(find.text('Replace belt'), findsOneWidget);
        await expectLater(tester, meetsGuideline(textContrastGuideline));
      },
    );
  }
}
