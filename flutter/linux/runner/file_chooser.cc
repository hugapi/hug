#include <flutter_linux/flutter_linux.h>
#include <gtk/gtk.h>

#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include <vector>

namespace {
void fail(FlMethodCall* call, const char* code) {
  fl_method_call_respond_error(call, code, nullptr, nullptr, nullptr);
}

// Read a bounded snapshot of the open file. O_NONBLOCK avoids a FIFO stall.
void read_selection(FlMethodCall* call, const char* path, size_t limit) {
  int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOCTTY);
  if (fd < 0) return fail(call, "read");
  struct stat info;
  if (fstat(fd, &info) != 0 || !S_ISREG(info.st_mode)) {
    close(fd);
    return fail(call, "read");
  }
  std::vector<uint8_t> data(limit + 1);
  size_t length = 0;
  while (length < data.size()) {
    ssize_t n = read(fd, data.data() + length, data.size() - length);
    if (n == 0) break;
    if (n < 0) {
      if (errno == EINTR) continue;
      close(fd);
      return fail(call, "read");
    }
    length += n;
  }
  close(fd);
  if (length > limit) return fail(call, "size");
  g_autoptr(FlValue) bytes = fl_value_new_uint8_list(data.data(), length);
  fl_method_call_respond_success(call, bytes, nullptr);
}

void choose(FlMethodChannel*, FlMethodCall* call, gpointer window) {
  FlValue* args = fl_method_call_get_args(call);
  if (g_strcmp0(fl_method_call_get_name(call), "choose") != 0 ||
      fl_value_get_type(args) != FL_VALUE_TYPE_MAP) {
    fl_method_call_respond_not_implemented(call, nullptr);
    return;
  }
  FlValue* limit = fl_value_lookup_string(args, "limit");
  if (!limit || fl_value_get_type(limit) != FL_VALUE_TYPE_INT ||
      fl_value_get_int(limit) < 1 || fl_value_get_int(limit) > 49152) {
    return fail(call, "limit");
  }
  g_autoptr(GtkFileChooserNative) dialog = gtk_file_chooser_native_new(
      "Choose file", GTK_WINDOW(window), GTK_FILE_CHOOSER_ACTION_OPEN,
      "Choose", "Cancel");
  auto* picker = GTK_FILE_CHOOSER(dialog);
  gtk_file_chooser_set_local_only(picker, TRUE);
  FlValue* accept = fl_value_lookup_string(args, "accept");
  if (accept && fl_value_get_type(accept) == FL_VALUE_TYPE_STRING) {
    auto* suggested = gtk_file_filter_new();
    gtk_file_filter_set_name(suggested, fl_value_get_string(accept));
    gtk_file_filter_add_mime_type(suggested, fl_value_get_string(accept));
    gtk_file_chooser_add_filter(picker, suggested);
    auto* all = gtk_file_filter_new();
    gtk_file_filter_set_name(all, "All files");
    gtk_file_filter_add_pattern(all, "*");
    gtk_file_chooser_add_filter(picker, all);
  }
  gtk_native_dialog_set_modal(GTK_NATIVE_DIALOG(dialog), TRUE);
  if (gtk_native_dialog_run(GTK_NATIVE_DIALOG(dialog)) != GTK_RESPONSE_ACCEPT) {
    fl_method_call_respond_success(call, nullptr, nullptr);
    return;
  }
  g_autofree char* path = gtk_file_chooser_get_filename(picker);
  if (!path) return fail(call, "read");
  read_selection(call, path, fl_value_get_int(limit));
}
}  // namespace

void register_file_chooser(FlView* view, GtkWindow* window) {
  auto* messenger = fl_engine_get_binary_messenger(fl_view_get_engine(view));
  g_autoptr(FlStandardMethodCodec) codec = fl_standard_method_codec_new();
  g_autoptr(FlMethodChannel) channel = fl_method_channel_new(
      messenger, "hug/file", FL_METHOD_CODEC(codec));
  fl_method_channel_set_method_call_handler(channel, choose, window, nullptr);
}
