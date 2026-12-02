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
| `mixin_docs(query="", page="", offset=0)` | Find official SpongePowered Mixin wiki pages by keyword, or read a page's Markdown source. |

The Mixin lookup searches selected pages from the [official SpongePowered wiki](https://github.com/SpongePowered/Mixin/wiki), not a catalog of every mod's mixins. For Forge setup, search for `Forge setup`. For a small real-world injection example, see [Fabric's ExampleMixin.java](https://github.com/FabricMC/fabric-example-mod/blob/1.20/src/main/java/com/example/mixin/ExampleMixin.java) (not Forge setup). Verify target classes and signatures for your project's mappings with `search_source` and `read_source`.
