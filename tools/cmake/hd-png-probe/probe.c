#include <png.h>
#include <stdio.h>
#include <string.h>
#include <zlib.h>
#if PNG_LIBPNG_VER != 10650 || ZLIB_VERNUM != 0x1320
#error The dependency probe must use the pinned libpng and zlib headers
#endif
#ifndef PNG_USER_MEM_SUPPORTED
#error Missing allocator support
#endif
int main(void)
{
    png_image image = { 0 };
    unsigned char rgba[4] = { 23, 41, 97, 255 }, out[4] = { 0 };
    unsigned char encoded[1024];
    png_alloc_size_t length = sizeof(encoded);
    image.version = PNG_IMAGE_VERSION;
    image.width = image.height = 1;
    image.format = PNG_FORMAT_RGBA;
    if (!png_image_write_to_memory(&image, encoded, &length, 0, rgba, 0, NULL)) return 1;
    png_image_free(&image);
    memset(&image, 0, sizeof(image));
    image.version = PNG_IMAGE_VERSION;
    if (!png_image_begin_read_from_memory(&image, encoded, length)) return 2;
    image.format = PNG_FORMAT_RGBA;
    if (image.width != 1 || image.height != 1 || !png_image_finish_read(&image, NULL, out, 0, NULL)) return 3;
    png_image_free(&image);
    if (memcmp(rgba, out, sizeof rgba)) return 4;
    printf("libpng %s, zlib %s: synthetic RGBA roundtrip PASS\n", png_get_libpng_ver(NULL), zlibVersion());
    return strcmp(png_get_libpng_ver(NULL), "1.6.50") || strcmp(zlibVersion(), "1.3.2");
}
