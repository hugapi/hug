import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/appearance.dart';
import 'package:hug_flutter/visual_block.dart';
import 'package:material_ui/material_ui.dart';

void main() {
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
