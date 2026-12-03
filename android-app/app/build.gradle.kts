plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

abstract class StylistNetworkPolicy : DefaultTask() {
    @get:Input abstract val host: Property<String>
    @get:OutputDirectory abstract val output: DirectoryProperty

    @TaskAction fun generate() {
        val domain = host.get().let { if (it.isEmpty()) "" else
            """<domain-config cleartextTrafficPermitted="true"><domain includeSubdomains="false">$it</domain></domain-config>""" }
        val file = output.file("xml/stylist_network_security.xml").get().asFile
        file.parentFile.mkdirs()
        file.writeText("""<network-security-config><base-config cleartextTrafficPermitted="false"/>$domain</network-security-config>""")
    }
}

val stylistHost = providers.gradleProperty("fitroomStylistHost").orElse("").get()
if (stylistHost.isNotEmpty()) {
    val parts = stylistHost.split(".").map { it.toIntOrNull() }
    require(parts.size == 4 && parts.all { it != null && it in 0..255 } &&
        parts.joinToString(".") == stylistHost && (parts[0] == 10 ||
        (parts[0] == 172 && parts[1] in 16..31) || (parts[0] == 192 && parts[1] == 168))) {
        "fitroomStylistHost must be an RFC1918 IPv4 address"
    }
}
androidComponents.onVariants(androidComponents.selector().withBuildType("debug")) { variant ->
    val task = tasks.register<StylistNetworkPolicy>("generateStylistNetworkPolicy") {
        host.set(stylistHost)
        output.set(layout.buildDirectory.dir("generated/stylistPolicy/debug/res"))
    }
    variant.sources.res?.addGeneratedSourceDirectory(task, StylistNetworkPolicy::output)
}

android {
    sourceSets["main"].assets.srcDir(rootProject.file("../shared/catalog"))
    namespace = "com.fitroom.ai"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        javaCompileOptions.annotationProcessorOptions.arguments["room.schemaLocation"] = "$projectDir/schemas"
        applicationId = "com.fitroom.ai"
        minSdk = 26
        targetSdk = 37
        versionCode = 14
        versionName = "1.0.13.5.3"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    buildTypes {
        debug { buildConfigField("String", "STYLIST_HOST", "\"$stylistHost\"") }
        release {
            buildConfigField("String", "STYLIST_HOST", "\"\"")
            optimization {
                enable = false
            }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    buildFeatures {
        buildConfig = true
        compose = true
    }
    testOptions.unitTests.isIncludeAndroidResources = true
}

dependencies {
    implementation("androidx.room:room-runtime:2.7.2")
    annotationProcessor("androidx.room:room-compiler:2.7.2")
    implementation(libs.navigation.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    testImplementation(libs.junit)
    testImplementation(platform(libs.androidx.compose.bom))
    testImplementation(libs.androidx.compose.ui.test.junit4)
    testImplementation(libs.robolectric)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.junit)
    debugImplementation(libs.androidx.compose.ui.test.manifest)
    debugImplementation(libs.androidx.compose.ui.tooling)
}
