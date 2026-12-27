import 'package:flutter/gestures.dart' show PointerDeviceKind;
import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/appearance.dart';
import 'package:hug_flutter/controls.dart' show hugTheme;
import 'package:material_ui/material_ui.dart';

void main() {
  for (final brightness in Brightness.values) {
    testWidgets(
      '$brightness stronger outlines follow input focus and button states',
      (t) async {
        var submissions = 0;
        final focus = FocusNode();
        addTearDown(focus.dispose);
        Future<void> show({bool contrast = false, String? local}) async {
          await t.pumpWidget(
            MaterialApp(
              theme: hugTheme(brightness),
              home: Scaffold(
                body: MediaQuery(
                  data: MediaQueryData(highContrast: contrast),
                  child: HugAppearance(
                    layers: [
                      {
                        'rules': {
                          'shared': {'interaction': 'strong', 'radius': 16},
                        },
                      },
                      if (local != null)
                        {
                          'rules': {
                            'shared': {'interaction': local},
                          },
                        },
                    ],
                    child: Column(
                      children: [
                        const TextField(autofocus: true),
                        FilledButton(
                          focusNode: focus,
                          onPressed: () {
                            submissions++;
                          },
                          child: const Text('Save'),
                        ),
                        const FilledButton(
                          onPressed: null,
                          child: Text('Locked'),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          );
          await t.pumpAndSettle();
        }

        await show();
        final button = find.widgetWithText(FilledButton, 'Save');
        final locked = find.widgetWithText(FilledButton, 'Locked');
        final bounds = t.getRect(button);
        Material material(Finder f) => t.widget<Material>(
          find.descendant(of: f, matching: find.byType(Material)).first,
        );
        BorderSide? edge(Finder f) =>
            (material(f).shape as OutlinedBorder?)?.side;
        final input = t.widget<InputDecorator>(find.byType(InputDecorator));
        expect(input.isFocused, isTrue);
        expect(input.decoration.focusedBorder?.borderSide.width, 3);
        expect(input.decoration.focusedErrorBorder?.borderSide.width, 3);
        await t.sendKeyEvent(LogicalKeyboardKey.tab);
        await t.pumpAndSettle();
        expect(focus.hasFocus, isTrue);
        expect(edge(button)?.width, 3);
        expect(
          edge(button)?.color,
          Theme.of(t.element(button)).colorScheme.onPrimary,
        );
        focus.unfocus();
        await t.pumpAndSettle();
        final mouse = await t.createGesture(kind: PointerDeviceKind.mouse);
        await mouse.addPointer();
        await mouse.moveTo(t.getCenter(button));
        await t.pumpAndSettle();
        expect(edge(button)?.width, 1.5);
        await mouse.down(t.getCenter(button));
        await t.pumpAndSettle();
        expect(edge(button)?.width, 4);
        await mouse.moveTo(t.getCenter(locked));
        await mouse.up();
        await t.pumpAndSettle();
        expect(edge(locked)?.width ?? 0, 0);
        expect(submissions, 0);
        await mouse.removePointer();
        expect(t.getRect(button), bounds);
        for (final contrast in [false, true]) {
          await show(contrast: contrast, local: contrast ? null : 'standard');
          focus.requestFocus();
          await t.pumpAndSettle();
          expect(edge(button)?.width ?? 0, 0);
          expect(
            t
                .widget<InputDecorator>(find.byType(InputDecorator))
                .decoration
                .focusedBorder,
            isNull,
          );
        }
        await show();
        expect(edge(button)?.width, 3);
        expect(submissions, 0);
      },
    );
  }
}
