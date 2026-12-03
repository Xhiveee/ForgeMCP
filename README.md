| Tool | Purpose |
| --- | --- |
| `gradle_tasks()` | List Gradle tasks from the trusted Forge 1.20.1 MDK. |
| `gradle_run(task, runner="wrapper")` | Run one validated Gradle task with the project wrapper, or system Gradle only when explicitly selected. |
| `prepare_sources()` | Resolve the exact version-mapped Forge/Minecraft sources archive through Gradle. |
| `search_source(query, package="", offset=0, limit=30)` | Search class paths and Java source text in the resolved sources archive. |
| `read_source(class_name, start_line=1, end_line=120)` | Read exact line ranges for top-level or nested classes from the resolved sources archive. |
| `read_class(class_name)` | Read the entire Java source file containing a class, without pagination. |
| `forge_docs_search(query)` | Search official Forge 1.20.1 documentation paths from the sitemap. |
| `forge_docs_read(path, offset=0)` | Read an official Forge 1.20.1 documentation article, including code examples. |
| `opengl_reference(symbol, offset=0)` | Read Khronos OpenGL/GLSL reference text and matching LWJGL 3.3.1 Java signatures when cached. |
| `image_info(path)` | Inspect a project PNG: size, power of two, alpha usage, opaque bounding box, palette, tiling edge mismatch. |
| `image_pixels(path, x=0, y=0, width=16, height=16)` | Show a region (max 64x64) as a character grid with coordinate rulers and a color legend. |
| `svg_to_png(output_path, svg="", svg_path="", width=16, height=16, crisp=True)` | Render SVG markup or a project SVG file to a PNG inside the project and return its `image_info`. |
