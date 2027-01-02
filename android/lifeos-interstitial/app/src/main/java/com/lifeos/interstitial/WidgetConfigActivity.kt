package com.lifeos.interstitial

import android.appwidget.AppWidgetManager
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

class WidgetConfigActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val appWidgetId = intent?.getIntExtra(
            AppWidgetManager.EXTRA_APPWIDGET_ID,
            AppWidgetManager.INVALID_APPWIDGET_ID
        ) ?: AppWidgetManager.INVALID_APPWIDGET_ID

        setResult(
            RESULT_CANCELED,
            Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, appWidgetId)
        )

        if (appWidgetId == AppWidgetManager.INVALID_APPWIDGET_ID) {
            finish()
            return
        }

        setContent {
            WidgetConfigScreen(
                appWidgetId = appWidgetId,
                onConfigured = {
                    val resultIntent = Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, appWidgetId)
                    setResult(RESULT_OK, resultIntent)
                    finish()
                },
                onCancel = { finish() }
            )
        }
    }
}

@Composable
fun WidgetAuthCard(
    store: LifeOsStore,
    colors: LifeOsColors,
    serverUrl: String,
    onServerUrlChange: ((String) -> Unit)? = null,
    onSignedIn: (AuthLoginResult) -> Unit,
    onSignedOut: () -> Unit = {}
) {
    val scope = rememberCoroutineScope()
    var signedIn by remember { mutableStateOf(store.isSignedIn) }
    var displayName by remember { mutableStateOf(store.signedInDisplayName.ifBlank { store.signedInUserId }) }
    var profiles by remember { mutableStateOf<List<ProfileSummary>>(emptyList()) }
    var selectedProfile by remember { mutableStateOf<ProfileSummary?>(null) }
    var pin by remember { mutableStateOf("") }
    var loadingProfiles by remember { mutableStateOf(false) }
    var signingIn by remember { mutableStateOf(false) }
    var statusMsg by remember { mutableStateOf("") }

    fun loadProfiles() {
        store.serverUrl = serverUrl
        loadingProfiles = true
        statusMsg = "Loading household profiles…"
        scope.launch {
            val res = LifeOsClient.fetchProfiles(serverUrl)
            loadingProfiles = false
            res.onSuccess { list ->
                profiles = list
                if (selectedProfile == null || list.none { it.id == selectedProfile?.id }) {
                    selectedProfile = list.firstOrNull { it.role == "adult" } ?: list.firstOrNull()
                }
                statusMsg = if (list.isEmpty()) "No profiles configured on server" else "Select your profile"
            }.onFailure { err ->
                statusMsg = "Could not load profiles: ${err.message}"
            }
        }
    }

    LaunchedEffect(signedIn) {
        if (!signedIn && profiles.isEmpty() && serverUrl.startsWith("http")) {
            loadProfiles()
        }
    }

    Surface(
        shape = RoundedCornerShape(14.dp),
        color = colors.surface,
        border = BorderStroke(1.dp, colors.border)
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Text(
                text = "WIDGET ACCOUNT",
                color = colors.accent,
                fontSize = 11.sp,
                fontFamily = FontFamily.Monospace,
                fontWeight = FontWeight.Bold
            )

            if (signedIn) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "Signed in as $displayName",
                            color = colors.text,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.SemiBold
                        )
                        Text(
                            text = "Home-screen widgets sync read-only pages for this profile.",
                            color = colors.textMuted,
                            fontSize = 12.sp
                        )
                    }
                    TextButton(
                        onClick = {
                            store.clearSession()
                            signedIn = false
                            displayName = ""
                            pin = ""
                            statusMsg = "Signed out"
                            onSignedOut()
                        }
                    ) {
                        Text("Sign Out", color = colors.red, fontSize = 12.sp)
                    }
                }
            } else {
                if (onServerUrlChange != null) {
                    OutlinedTextField(
                        value = serverUrl,
                        onValueChange = onServerUrlChange,
                        label = { Text("Life OS Server URL") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedTextColor = colors.text,
                            unfocusedTextColor = colors.text,
                            focusedBorderColor = colors.accent,
                            unfocusedBorderColor = colors.border,
                            focusedLabelColor = colors.accent,
                            unfocusedLabelColor = colors.textMuted
                        )
                    )
                }

                Text(
                    text = "Sign in once with your Life OS profile so home-screen widgets can read your pages.",
                    color = colors.textMuted,
                    fontSize = 12.sp
                )

                if (profiles.isNotEmpty()) {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        profiles.chunked(2).forEach { rowProfiles ->
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(8.dp)
                            ) {
                                rowProfiles.forEach { prof ->
                                    val isSelected = selectedProfile?.id == prof.id
                                    val profColor = colors.accentFor(prof.accent)
                                    OutlinedButton(
                                        onClick = {
                                            selectedProfile = prof
                                            pin = ""
                                        },
                                        modifier = Modifier.weight(1f),
                                        border = BorderStroke(1.dp, if (isSelected) profColor else colors.border),
                                        colors = ButtonDefaults.outlinedButtonColors(
                                            containerColor = if (isSelected) profColor.copy(alpha = 0.16f) else Color.Transparent,
                                            contentColor = if (isSelected) profColor else colors.text
                                        )
                                    ) {
                                        Text(prof.displayName, fontSize = 13.sp, maxLines = 1)
                                    }
                                }
                                if (rowProfiles.size == 1) {
                                    Spacer(modifier = Modifier.weight(1f))
                                }
                            }
                        }
                    }
                }

                if (selectedProfile?.hasPin == true) {
                    OutlinedTextField(
                        value = pin,
                        onValueChange = { pin = it },
                        label = { Text("Profile PIN") },
                        singleLine = true,
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                        modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedTextColor = colors.text,
                            unfocusedTextColor = colors.text,
                            focusedBorderColor = colors.accent,
                            unfocusedBorderColor = colors.border,
                            focusedLabelColor = colors.accent,
                            unfocusedLabelColor = colors.textMuted
                        )
                    )
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    OutlinedButton(
                        onClick = { loadProfiles() },
                        enabled = !loadingProfiles && !signingIn,
                        border = BorderStroke(1.dp, colors.border),
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = colors.text)
                    ) {
                        Text(if (loadingProfiles) "Loading…" else "Load Profiles", fontSize = 12.sp)
                    }

                    Button(
                        onClick = {
                            val prof = selectedProfile ?: return@Button
                            store.serverUrl = serverUrl
                            signingIn = true
                            statusMsg = "Signing in…"
                            scope.launch {
                                val res = LifeOsClient.login(store, prof.id, pin)
                                signingIn = false
                                res.onSuccess { auth ->
                                    signedIn = true
                                    displayName = auth.displayName
                                    pin = ""
                                    statusMsg = ""
                                    onSignedIn(auth)
                                }.onFailure { err ->
                                    statusMsg = "Sign-in failed: ${err.message}"
                                }
                            }
                        },
                        enabled = selectedProfile != null && !signingIn && (selectedProfile?.hasPin != true || pin.isNotBlank()),
                        modifier = Modifier.weight(1f),
                        colors = ButtonDefaults.buttonColors(containerColor = colors.accent, contentColor = Color.White)
                    ) {
                        Text(if (signingIn) "Signing in…" else "Sign In")
                    }
                }
            }

            if (statusMsg.isNotBlank()) {
                Text(
                    text = statusMsg,
                    color = colors.textMuted,
                    fontSize = 11.5.sp,
                    fontFamily = FontFamily.Monospace
                )
            }
        }
    }
}

@Composable
private fun WidgetConfigScreen(
    appWidgetId: Int,
    onConfigured: () -> Unit,
    onCancel: () -> Unit
) {
    val context = LocalContext.current
    val store = remember { LifeOsStore(context) }
    val scope = rememberCoroutineScope()

    val interstitialPayload = remember { store.loadPayload() }
    val colors = rememberLifeOsColors(interstitialPayload)

    val existingConfig = remember { store.loadWidgetConfig(appWidgetId) }
    var serverUrl by remember { mutableStateOf(store.serverUrl) }
    var isSignedIn by remember { mutableStateOf(store.isSignedIn) }
    var catalog by remember { mutableStateOf(store.loadWidgetCatalog()) }
    var selectedPageId by remember { mutableStateOf(existingConfig?.pageId ?: "") }
    var includeDone by remember { mutableStateOf(existingConfig?.includeDone ?: false) }
    var loadingCatalog by remember { mutableStateOf(false) }
    var saving by remember { mutableStateOf(false) }
    var statusText by remember { mutableStateOf("") }

    fun refreshCatalog() {
        if (!store.isSignedIn) return
        loadingCatalog = true
        statusText = "Loading available pages…"
        scope.launch {
            val res = LifeOsClient.fetchWidgetCatalog(store)
            loadingCatalog = false
            res.onSuccess { fresh ->
                catalog = fresh
                if (selectedPageId.isBlank() || fresh.pages.none { it.id == selectedPageId }) {
                    selectedPageId = fresh.pages.firstOrNull()?.id ?: ""
                }
                statusText = ""
            }.onFailure { err ->
                statusText = err.message ?: "Failed to load widget catalog"
            }
        }
    }

    LaunchedEffect(isSignedIn) {
        if (isSignedIn) {
            refreshCatalog()
        }
    }

    val pages = catalog?.pages.orEmpty()

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(colors.bg)
            .safeDrawingPadding()
            .padding(horizontal = 18.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    text = "LIFE OS WIDGET",
                    color = colors.accent,
                    fontSize = 11.sp,
                    fontFamily = FontFamily.Monospace,
                    fontWeight = FontWeight.Bold
                )
                Text(
                    text = "Configure Home Widget",
                    color = colors.text,
                    fontSize = 22.sp,
                    fontWeight = FontWeight.Bold
                )
                Text(
                    text = "Choose a read-only Life OS page to display on your home screen.",
                    color = colors.textMuted,
                    fontSize = 13.sp
                )
            }
        }

        item {
            WidgetAuthCard(
                store = store,
                colors = colors,
                serverUrl = serverUrl,
                onServerUrlChange = { serverUrl = it },
                onSignedIn = {
                    isSignedIn = true
                    refreshCatalog()
                },
                onSignedOut = {
                    isSignedIn = false
                    catalog = null
                    selectedPageId = ""
                }
            )
        }

        if (isSignedIn) {
            item {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "SELECT PAGE",
                        color = colors.textMuted,
                        fontSize = 11.sp,
                        fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.Bold
                    )
                    TextButton(
                        onClick = { refreshCatalog() },
                        enabled = !loadingCatalog,
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 0.dp)
                    ) {
                        Text(
                            text = if (loadingCatalog) "Loading…" else "Refresh List",
                            color = colors.accent,
                            fontSize = 12.sp
                        )
                    }
                }
            }

            if (pages.isEmpty() && !loadingCatalog) {
                item {
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = colors.surface,
                        border = BorderStroke(1.dp, colors.border)
                    ) {
                        Text(
                            text = statusText.ifBlank { "No widget pages available for this profile." },
                            color = colors.textMuted,
                            fontSize = 13.sp,
                            modifier = Modifier.padding(14.dp)
                        )
                    }
                }
            } else {
                items(pages) { page ->
                    val isSelected = selectedPageId == page.id
                    val accent = colors.accentFor(page.accent)
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = if (isSelected) accent.copy(alpha = 0.14f) else colors.surface,
                        border = BorderStroke(
                            width = if (isSelected) 1.5.dp else 1.dp,
                            color = if (isSelected) accent else colors.border
                        ),
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { selectedPageId = page.id }
                    ) {
                        Column(
                            modifier = Modifier.padding(14.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Text(
                                    text = page.title,
                                    color = colors.text,
                                    fontSize = 15.sp,
                                    fontWeight = FontWeight.SemiBold
                                )
                                Text(
                                    text = page.scope.uppercase(),
                                    color = accent,
                                    fontSize = 10.sp,
                                    fontFamily = FontFamily.Monospace,
                                    fontWeight = FontWeight.Bold
                                )
                            }
                            if (page.description.isNotBlank()) {
                                Text(
                                    text = page.description,
                                    color = colors.textMuted,
                                    fontSize = 12.5.sp
                                )
                            }
                        }
                    }
                }
            }

            item {
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = colors.surface,
                    border = BorderStroke(1.dp, colors.border)
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 14.dp, vertical = 10.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(modifier = Modifier.weight(1f).padding(end = 8.dp)) {
                            Text(
                                text = "Include checked / done items",
                                color = colors.text,
                                fontSize = 13.5.sp,
                                fontWeight = FontWeight.Medium
                            )
                            Text(
                                text = "Off shows only open items to keep the widget focused",
                                color = colors.textMuted,
                                fontSize = 11.5.sp
                            )
                        }
                        Switch(
                            checked = includeDone,
                            onCheckedChange = { includeDone = it }
                        )
                    }
                }
            }
        }

        if (statusText.isNotBlank() && pages.isNotEmpty()) {
            item {
                Text(
                    text = statusText,
                    color = colors.textMuted,
                    fontSize = 12.sp,
                    fontFamily = FontFamily.Monospace
                )
            }
        }

        item {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                OutlinedButton(
                    onClick = onCancel,
                    modifier = Modifier.weight(1f),
                    border = BorderStroke(1.dp, colors.border),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = colors.text)
                ) {
                    Text("Cancel")
                }

                Button(
                    onClick = {
                        if (selectedPageId.isBlank()) return@Button
                        saving = true
                        statusText = "Syncing widget data…"
                        store.saveWidgetConfig(
                            appWidgetId,
                            WidgetConfig(pageId = selectedPageId, includeDone = includeDone)
                        )
                        scope.launch {
                            LifeOsClient.fetchWidgetPage(store, appWidgetId)
                            LifeOsWidgetProvider.updateWidget(context, appWidgetId, refreshing = false)
                            WidgetSyncScheduler.ensurePeriodicSync(context)
                            saving = false
                            onConfigured()
                        }
                    },
                    enabled = isSignedIn && selectedPageId.isNotBlank() && !saving,
                    modifier = Modifier.weight(1f),
                    colors = ButtonDefaults.buttonColors(containerColor = colors.accent, contentColor = Color.White)
                ) {
                    Text(if (saving) "Saving…" else if (existingConfig != null) "Save Widget" else "Add Widget")
                }
            }
        }

        item { Spacer(modifier = Modifier.height(16.dp)) }
    }
}
