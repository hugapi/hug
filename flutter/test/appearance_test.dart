import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/appearance.dart';
import 'package:hug_flutter/controls.dart' show hugTheme;
import 'package:hug_flutter/visual_block.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  test('Rule order is local to each scope and ignores nonmatching axes', () {
    const axes = {'web', 'dark', 'narrow', 'linux'};
    const rules = {
      'web+narrow+dark': {'scale': 150, 'spacing': 8},
      'native': {'scale': 110},
      'web': {'scale': 125},
      'shared': {'scale': 100},
      'wide': {'scale': 175},
    };
    expect(matchingAppearanceRules(rules.keys, axes), [
      'shared',
      'web',
      'web+narrow+dark',
    ]);
    expect(
      resolveAppearance([
        {'rules': rules},
        {
          'rules': {
            'shared': {'scale': 90},
          },
        },
      ], axes),
      {'scale': 90, 'spacing': 8},
    );
  });

  testWidgets(
    'Heading and help respect explicit weight and recover their own defaults',
    (t) async {
      Future<void> show(String? outer, String? inner) async {
        await t.pumpWidget(
          MaterialApp(
            theme: hugTheme(Brightness.light),
            home: Scaffold(
              body: HugAppearance(
                layers: [
                  {
                    'rules': {
                      'shared': {'emphasis': ?outer},
                    },
                  },
                ],
                child: HugVisualBlock(
                  node: {
                    'kind': 'column',
                    'children': [
                      for (final kind in ['heading', 'help', 'label'])
                        {
                          'kind': kind,
                          'text': kind,
                          if (inner != null)
                            'style': {
                              'shared': {'emphasis': inner},
                            },
                        },
                    ],
                  },
                  render: (_) => const SizedBox(),
                ),
              ),
            ),
          ),
        );
        await t.pumpAndSettle();
      }

      FontWeight? weight(String name) =>
          t.widget<Text>(find.text(name)).style!.fontWeight;
      await show(null, null);
      expect(weight('heading'), FontWeight.bold);
      final baseline = weight('help');
      expect(baseline, isNot(FontWeight.bold));
      for (final pair in [
        ('normal', 'bold'),
        ('bold', 'normal'),
        ('bold', null),
        ('normal', null),
      ]) {
        await show(pair.$1, pair.$2);
        for (final name in ['heading', 'help', 'label']) {
          expect(
            weight(name),
            (pair.$2 ?? pair.$1) == 'bold'
                ? FontWeight.bold
                : FontWeight.normal,
          );
        }
      }
      await show(null, null);
      expect(weight('heading'), FontWeight.bold);
      expect(weight('help'), baseline);
    },
  );

  testWidgets('Narrow simulated web and nested token reset', (t) async {
    const layers = [
      {
        'scope': 'project',
        'rules': {
          'shared': {'font': 'mono', 'scale': 110},
          'web+narrow': {'scale': 130},
        },
      },
      {
        'scope': 'pkg/',
        'rules': {
          'dark': {'density': 'compact'},
        },
      },
    ];
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: HugAppearance(
            renderer: 'web',
            platform: 'ios',
            layers: layers,
            child: HugVisualBlock(
              node: const {
                'kind': 'column',
                'children': [
                  {'kind': 'heading', 'text': 'Notes'},
                  {
                    'kind': 'text',
                    'text': 'Instructions',
                    'style': {
                      'shared': {'font': 'serif'},
                    },
                  },
                ],
              },
              render: (_) => const SizedBox(),
            ),
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
    TextStyle? style(String label) => t.widget<Text>(find.text(label)).style;
    final size = style('Notes')!.fontSize!;
    expect(style('Notes')!.fontFamily, 'monospace');

    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(390, 800);
    addTearDown(t.view.resetDevicePixelRatio);
    addTearDown(t.view.resetPhysicalSize);
    await t.pumpAndSettle();
    expect(style('Notes')!.fontSize, closeTo(size * 130 / 110, .01));
    final child = Theme.of(t.element(find.text('Instructions')));
    expect(child.textTheme.bodyMedium!.fontFamily, 'serif');
    expect(resolveAppearance(layers, {'web', 'wide', 'light'}), {
      'font': 'mono',
      'scale': 110,
    });
  });
}
