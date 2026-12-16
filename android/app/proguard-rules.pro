# kotlinx.serialization
-keepattributes *Annotation*, InnerClasses, Signature, Exceptions
-keepclassmembers @kotlinx.serialization.Serializable class com.example.mangatoanime.** {
    *** Companion;
    kotlinx.serialization.KSerializer serializer(...);
}
# Retrofit (interfaces con suspend)
-keep,allowobfuscation,allowshrinking interface retrofit2.Call
-keep,allowobfuscation,allowshrinking class kotlin.coroutines.Continuation
-keep interface com.example.mangatoanime.data.MangaApi { *; }
