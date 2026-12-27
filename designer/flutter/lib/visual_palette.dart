import 'package:material_ui/material_ui.dart';

const visualItems = <String, (String, IconData)>{
  'heading': ('Heading', Icons.title),
  'text': ('Paragraph', Icons.subject),
  'label': ('Label', Icons.label_outline),
  'help': ('Help', Icons.help_outline),
  'divider': ('Divider', Icons.horizontal_rule),
  'spacer': ('Spacer', Icons.space_bar),
  'icon': ('Icon', Icons.star_outline),
  'row': ('Row', Icons.view_column_outlined),
  'column': ('Column', Icons.view_agenda_outlined),
  'stack': ('Stack', Icons.layers_outlined),
  'grid': ('Grid', Icons.grid_view_outlined),
  'group': ('Group', Icons.workspaces_outline),
  'card': ('Card', Icons.crop_landscape),
  'tabs': ('Tabs', Icons.tab_outlined),
};
const visualContainers = {
  'row',
  'column',
  'stack',
  'grid',
  'group',
  'card',
  'tabs',
};

/// Pick by keyboard, click to insert at the active position or drag to a gap.
/// The data is a kind, never a guessed binding or a project identity.
class VisualPalette extends StatelessWidget {
  const VisualPalette({super.key, required this.onInsert});
  final ValueChanged<String> onInsert;

  @override
  Widget build(BuildContext context) => MenuAnchor(
    builder: (context, controller, _) => FilledButton.tonalIcon(
      onPressed: () =>
          controller.isOpen ? controller.close() : controller.open(),
      icon: const Icon(Icons.add_circle_outline),
      label: const Text('Insert content'),
    ),
    menuChildren: [
      for (final item in visualItems.entries) ...[
        if (item.key == 'row') const Divider(height: 8),
        Builder(
          builder: (context) {
            final (name, icon) = item.value;
            return Draggable<String>(
              data: 'new:${item.key}',
              maxSimultaneousDrags: 1,
              onDragStarted: () => MenuController.maybeOf(context)?.close(),
              feedback: Material(
                elevation: 5,
                borderRadius: BorderRadius.circular(10),
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 14,
                    vertical: 10,
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(icon, size: 20),
                      const SizedBox(width: 10),
                      Text(name),
                    ],
                  ),
                ),
              ),
              child: MenuItemButton(
                // Keep arrow navigation inside the open menu, away from the
                // Layout dropdown and the layers behind it.
                autofocus: item.key == visualItems.keys.first,
                onPressed: () => onInsert(item.key),
                leadingIcon: Icon(icon, size: 20),
                trailingIcon: const Icon(Icons.drag_indicator, size: 18),
                child: Text(name),
              ),
            );
          },
        ),
      ],
    ],
  );
}
