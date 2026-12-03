package com.fitroom.ai.ai.history;

import androidx.annotation.NonNull;
import androidx.room.*;
import java.util.List;
import kotlinx.coroutines.flow.Flow;

@Database(entities = {ChatDatabase.Dialog.class, ChatDatabase.Message.class, ChatDatabase.Selection.class, ChatDatabase.SavedFitting.class},
        version = 5, autoMigrations = {@AutoMigration(from = 1, to = 2), @AutoMigration(from = 2, to = 3),
                @AutoMigration(from = 3, to = 4), @AutoMigration(from = 4, to = 5)})
public abstract class ChatDatabase extends RoomDatabase {
    public abstract Queries chats();
    public abstract Fittings fittings();

    @Entity(tableName = "fittings", indices = {@Index(value = "requestId", unique = true), @Index("created")})
    public static class SavedFitting {
        @NonNull @ColumnInfo(defaultValue = "'1:1'") public String ratio = "1:1";
        @PrimaryKey(autoGenerate = true) public long id;
        @NonNull public String requestId = "", productId = "", name = "", currency = "KZT";
        @NonNull public String beforeFile = "", afterFile = "";
        public int price;
        public long created;
    }

    @Dao public interface Fittings {
        @Query("SELECT * FROM fittings ORDER BY created DESC, id DESC") Flow<List<SavedFitting>> observeAll();
        @Query("SELECT * FROM fittings WHERE requestId=:request") Flow<SavedFitting> observe(String request);
        @Query("SELECT * FROM fittings ORDER BY created DESC, id DESC") List<SavedFitting> all();
        @Query("SELECT * FROM fittings WHERE requestId=:request") SavedFitting find(String request);
        @Insert(onConflict = OnConflictStrategy.IGNORE) long insert(SavedFitting row);
        @Query("DELETE FROM fittings WHERE requestId=:request") void delete(String request);
    }

    @Entity(tableName = "dialogs", indices = @Index("updated"))
    public static class Dialog {
        @PrimaryKey @NonNull public String id = "";
        @NonNull public String title = "", draft = "";
        public long created, updated;
        public int scroll;
        public boolean named;
        public String contextJson;
    }

    @Entity(tableName = "messages", foreignKeys = @ForeignKey(entity = Dialog.class,
            parentColumns = "id", childColumns = "dialogId", onDelete = ForeignKey.CASCADE),
            indices = @Index(value = {"dialogId", "position"}, unique = true))
    public static class Message {
        @PrimaryKey @NonNull public String id = "";
        @NonNull public String dialogId = "", role = "", text = "", state = "";
        public long sent;
        public int position;
        public String outfitsJson;
        public String photoName;
    }

    @Entity(tableName = "selection")
    public static class Selection {
        @PrimaryKey public int singleton;
        public String active;
        public long retryAt;
    }

    @Dao public interface Queries {
        @Query("SELECT * FROM dialogs ORDER BY updated DESC, id") List<Dialog> dialogs();
        @Query("SELECT * FROM messages ORDER BY dialogId, position") List<Message> messages();
        @Query("SELECT * FROM selection WHERE singleton=0") Selection selection();
        @Upsert void saveDialog(Dialog dialog);
        @Upsert void saveMessage(Message message);
        @Upsert void saveSelection(Selection selection);
        @Query("DELETE FROM dialogs WHERE id=:id") void delete(String id);
        @Query("UPDATE messages SET state='Interrupted' WHERE state='Loading'") void interrupt();
    }
}
